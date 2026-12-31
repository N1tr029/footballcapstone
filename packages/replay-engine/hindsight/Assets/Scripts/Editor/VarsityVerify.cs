using System;
using System.IO;
using Hindsight.Data;
using Hindsight.Playback;
using UnityEditor;
using UnityEngine;

namespace Hindsight.EditorTools
{
    /// <summary>Check the shipped prefabs through the same clock and model pool as film review.</summary>
    public static class VarsityVerify
    {
        [MenuItem("Hindsight/Verify Varsity Replay")]
        public static void Run()
        {
            var root = new GameObject("Varsity verification");
            var playback = root.AddComponent<PlaybackController>();
            try
            {
                playback.Configure(AssetDatabase.LoadAssetAtPath<PlayerView>("Assets/Prefabs/PlayerAnimated.prefab"),
                    AssetDatabase.LoadAssetAtPath<BallView>("Assets/Prefabs/BallModel.prefab"));
                var path = Path.Combine(Application.streamingAssetsPath, "plays", "2022090800_2860.json");
                playback.SetPlay(JsonUtility.FromJson<PlayData>(File.ReadAllText(path)));
                var t = playback.Timeline;
                int runner = t.TackledPlayer;
                PlayerView subject = playback.PlayerViews[runner];
                playback.Scrub(68);
                var hand = subject.BallHoldPosition;
                var eye = subject.EyePosition;
                Require(!subject.transform.Find("Model").gameObject.activeSelf, "Two player models active.");
                Require(!playback.Ball.transform.Find("Model").gameObject.activeSelf, "Original ball still active.");
                var body = subject.transform.Find("Varsity").GetComponentInChildren<SkinnedMeshRenderer>();
                Require(body && body.enabled && body.sharedMesh.vertexCount > 1000 &&
                    body.sharedMaterial.shader.isSupported, "Athlete mesh or shader unavailable.");
                subject.SetHidden(true);
                Require(!body.enabled, "Body visible inside helmet camera.");
                subject.SetTracked(false);
                subject.SetHidden(false);
                Require(!body.enabled, "Offscreen body returned when leaving helmet camera.");
                subject.SetTracked(true);
                Require(body.enabled, "Visible body missing after POV.");

                for (float frame = 0; frame <= t.LastFrame; frame += .5f)
                {
                    playback.Scrub(frame);
                    for (int i = 0; i < t.Players.Length; ++i)
                    {
                        var view = playback.PlayerViews[i];
                        Require(view.Tracked == playback.ShowPlayer(i,frame), "Visibility disagrees with the film.");
                        if (!view.Tracked) continue;
                        Vector2 xy = t.PlayerPosition(i,frame);
                        Vector3 expected = new(xy.x, t.Contact.JumpHeight(i,frame), xy.y);
                        Require(Vector3.Distance(expected,view.transform.position) < .001f, "Pose moved a tracking root.");
                        Require(Vector3.Distance(view.EyePosition,expected) < 3f &&
                                Vector3.Distance(view.BallHoldPosition,expected) < 3f, "Pose lost its head or hand.");
                    }
                }
                Require(subject.EyePosition.y < .85f, "Carrier stayed upright after the finish.");
                playback.Scrub(68);
                Require(Vector3.Distance(subject.EyePosition,eye) < .003f &&
                    Vector3.Distance(subject.BallHoldPosition,hand) < .003f, "Reverse seek changed the pose.");
                VerifyFilm(playback);
                Debug.Log("[Hindsight] Varsity passed tracking, film kits, labels, visibility, fall and reverse seek.");
            }
            finally
            {
                foreach (var view in playback.PlayerViews) view.Dispose();
                UnityEngine.Object.DestroyImmediate(root);
            }
        }

        static void VerifyFilm(PlaybackController playback)
        {
            string fixture = Path.Combine(Application.dataPath, "../../../../docs/examples/nfl_sf_sea_auto.play.json");
            var film = JsonUtility.FromJson<PlayData>(File.ReadAllText(fixture));
            film.filmKits = new[] { new FilmKit
            {
                club = film.players[0].club, sampledPlayers = 8, jersey = "#293D81",
                trim = "#F9EA45", helmet = "#E6CD78", pants = "#BEC4DF"
            }};
            playback.SetPlay(film);
            var view = playback.PlayerViews[0];
            var body = view.transform.Find("Varsity").GetComponent<SkinnedMeshRenderer>();
            var kit = TeamColors.ForPlayer(view.Info,film);
            var properties = new MaterialPropertyBlock();
            body.GetPropertyBlock(properties);
            Require(properties.GetFloat("_Number") == -1, "A reused player retained a number from the last game.");
            Require(properties.GetColor("_Helmet") == kit.Helmet && properties.GetColor("_Pants") == kit.Pants &&
                properties.GetColor("_Jersey") == kit.Jersey, "The reconstructed uniform lost its film colors.");
            view.Info.jerseyNumber = 24;
            view.RefreshNumber(kit);
            body.GetPropertyBlock(properties);
            Require(properties.GetFloat("_Number") == 24, "Label change did not reach the athlete material.");
            var t = playback.Timeline;
            int f = 0;
            while (f<t.FrameCount && t.PlayerObserved(0,f)) f++;
            Require(f<t.FrameCount, "Fixture requires an estimated position.");
            playback.Scrub(f);
            Require(view.Tracked && body.enabled, "Estimated player hidden before the filter was applied.");
            playback.ToggleEstimates();
            Require(!view.Tracked && !body.enabled, "Hide estimates left a visible athlete.");
            playback.ToggleEstimates();
            Require(view.Tracked && body.enabled, "Player did not return after clearing the filter.");
            Require(t.FilmSnapper>=0 && t.Players[t.FilmSnapper].nflId==film.frames[t.SnapIndex].ball.carrierNflId,
                "The unlabelled snap carrier did not take the center stance.");
            int defender=Array.FindIndex(t.Players,x=>x.side=="defense");
            var id=t.Players[defender].nflId;
            var raw=Array.Find(film.frames[t.SnapIndex].players,x=>x.nflId==id);
            foreach(var frame in film.frames)
            {
                var player=Array.Find(frame.players,x=>x.nflId==id);
                if(player==null)continue;
                player.x=raw.x;player.y=raw.y;player.o=88;player.oSource="from_velocity";
            }
            var set=new PlayTimeline(film);
            Require(Mathf.Abs(Mathf.DeltaAngle(set.PoseFacing(defender,set.SnapIndex),-90))<24 &&
                set.PlayerOrientation(defender,set.SnapIndex)==88, "Velocity noise turned a set defender or changed the recording.");
            raw.oSource="measured";
            var measured=new PlayTimeline(film);
            Require(Mathf.Abs(Mathf.DeltaAngle(measured.PoseFacing(defender,set.SnapIndex),88))<.01f,
                "Formation alignment overwrote a measured heading.");
            raw.oSource="from_velocity";
            film.provenance=new PlayProvenance { mirrored=true };
            film.RestoreSourceOrientation();
            var restored=new PlayTimeline(film);
            Require(restored.FilmSnapper==t.FilmSnapper && restored.Play.DisplayAttackSign==-1 &&
                Mathf.Abs(Mathf.DeltaAngle(restored.PoseFacing(defender,restored.SnapIndex),90))<24 &&
                Mathf.Abs(Mathf.DeltaAngle(restored.PoseFacing(t.FilmSnapper,restored.SnapIndex),-90))<35,
                "Source orientation reversed the set formation or lost the center.");
            playback.Clear();
            Require(playback.PlayerViews.Count==0 && !body.enabled, "A parked player remained on film.");
            playback.SetPlay(film);
            playback.Scrub(restored.SnapIndex);
            Require(playback.PlayerViews[0]==view && view.Tracked && body.enabled,
                "Reopening the clip lost the roster or left a player hidden.");
        }

        static void Require(bool ok, string message)
        {
            if (!ok) throw new InvalidOperationException(message);
        }
    }
}
