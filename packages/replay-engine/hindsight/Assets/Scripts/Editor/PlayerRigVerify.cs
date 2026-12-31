using Hindsight.Data;
using Hindsight.Cameras;
using Hindsight.Playback;
using UnityEditor;
using UnityEngine;

namespace Hindsight.EditorTools
{
    /// <summary>Run the actual imported FBX and avatar, including their manual animation graph.</summary>
    public static class PlayerRigVerify
    {
        [MenuItem("Hindsight/Verify Player Rig")]
        public static void Run()
        {
            var prefab = AssetDatabase.LoadAssetAtPath<PlayerView>("Assets/Prefabs/PlayerAnimated.prefab");
            Require(prefab && prefab.FallClipLength > 0f, "The animated player prefab requires a fall clip.");
            PlayerView view = Object.Instantiate(prefab);
            try
            {
                var animator = view.GetComponentInChildren<Animator>();
                var kit = TeamColors.For("BUF", true);
                view.Setup(new PlayerInfo { jerseyNumber = 24, position = "RB" }, kit);
                LODGroup group = view.GetComponentInChildren<LODGroup>();
                Require(group && group.lodCount == 2, "Helmet LOD is not attached.");
                var levels = group.GetLODs();
                view.SetHidden(true);
                foreach (var level in levels)
                    foreach (Renderer r in level.renderers)
                        Require(!r.enabled, "Helmet visible inside POV camera.");
                view.SetTracked(false);
                view.SetHidden(false);
                Require(!levels[1].renderers[0].enabled, "Hidden player left a floating field helmet.");
                view.SetTracked(true);
                Require(levels[1].renderers[0].enabled, "Tracked helmet was not restored.");
                Transform hip = animator.GetBoneTransform(HumanBodyBones.Hips);
                Transform left = animator.GetBoneTransform(HumanBodyBones.LeftFoot);
                Transform right = animator.GetBoneTransform(HumanBodyBones.RightFoot);
                Transform wrist = animator.GetBoneTransform(HumanBodyBones.RightHand);
                Transform head = animator.GetBoneTransform(HumanBodyBones.Head);
                Vector3 origin = new(61f, 0f, 27f);

                void Sample(Vector2 velocity, float phase, float jump = 0f, float fall = -1f)
                {
                    view.SetPose(origin + Vector3.up * (jump * .5f), 90f);
                    view.SetFallen(fall, .5f);
                    view.SetMotion(velocity, 0f, .3f, carry: 1f, jump: jump, cycles: phase);
                    Require((view.transform.position - origin - Vector3.up * (jump * .5f)).sqrMagnitude < 1e-7f,
                        "A pose changed the tracking root.");
                    Require(view.BallHoldPosition.y > .08f && view.BallHoldPosition.y < 3f,
                        "The carried ball is out of reach or inside the turf.");
                }

                Sample(Vector2.zero, 0f);
                float ready = head.position.y;
                Vector2 sprint = new(0, 8f);
                Sample(sprint, .12f);
                Vector3 foot = left.position, hand = wrist.position, ball = view.BallHoldPosition;
                Require((ball - hand).magnitude < .28f, "The carried football left the right arm.");
                Sample(sprint, .62f);
                Require((foot - left.position).magnitude > .18f, "The sprint did not change support feet.");
                Sample(new Vector2(3f, 0f), .32f);
                Require((left.position - right.position).magnitude > .12f, "Shuffle crossed the feet.");
                Sample(sprint, .30f, jump: 1f);
                Require(Mathf.Min(left.position.y, right.position.y) > .55f, "Jump did not gather the feet.");
                for (int i = 0; i <= 6; i++)
                {
                    Sample(sprint, .32f, fall: .50f + .04f * i);
                    Require(Mathf.Max(left.position.y, right.position.y) < .49f &&
                            (left.position - right.position).magnitude < .99f,
                        "Landing threw the legs off the turf or split the feet.");
                }
                Debug.Log($"[Hindsight] Player rig ready head {ready:F2}, down head {head.position.y:F2}, " +
                    $"down hips {hip.position.y:F2}, down ball {view.BallHoldPosition.y:F2} yd.");
                Require(head.position.y < .6f && hip.position.y < .6f, "Fall did not reach the field.");
                Sample(sprint, .12f);
                Require((left.position - foot).magnitude < .003f && (wrist.position - hand).magnitude < .003f &&
                    (view.BallHoldPosition - ball).magnitude < .003f, "Scrubbing changed a repeated pose.");
                VerifyPlant(view, left);
                VerifyRecordedContact(view, wrist);
                VerifyCamera(view, prefab);
                VerifyFabric(view);
                Debug.Log("[Hindsight] Player rig passed sprint, plant, shuffle, jump, possession, fall and reverse seek.");
            }
            finally
            {
                view.Dispose();
                Object.DestroyImmediate(view.gameObject);
            }
        }

        static void VerifyFabric(PlayerView view)
        {
            var film = new PlayData
            {
                clipName = "uniform",
                filmKits = new[] { new FilmKit
                {
                    club = "A", jersey = "#203860", trim = "#24345A", helmet = "#EBD08D",
                    pants = "#DFDFDF", sampledPlayers = 6
                } }
            };
            var person = new PlayerInfo { club = "A", trackId = "p08", jerseyNumber = 8 };
            var kit = TeamColors.ForPlayer(person, film);
            Require(Mathf.Abs(kit.Jersey.grayscale - kit.Number.grayscale) > .55f &&
                ((Color32)kit.Helmet).r == 235 && ((Color32)kit.Pants).b == 223,
                "Low contrast trim hid the number or film swatches were lost.");
            film.filmKits[0].trim = "";
            Require(TeamColors.ForPlayer(person, film).Jersey == kit.Jersey, "Missing trim discarded a measured jersey.");
            view.Setup(person, kit);
            var shirt = System.Array.Find(view.GetComponentsInChildren<Renderer>(true), r => r.name == "shirt");
            Require(shirt, "Uniform test found no skinned shirt.");
            var block = new MaterialPropertyBlock();
            shirt.GetPropertyBlock(block);
            var texture = block.GetTexture("_BaseMap") as Texture2D;
            Require(texture && texture.isReadable, "No painted jersey texture.");
            void CheckPanel(float center, float bottom, Color32 expected)
            {
                int x = Mathf.RoundToInt(center * texture.width);
                int y = Mathf.RoundToInt(bottom * texture.height);
                var pixel = texture.GetPixelData<Color32>(0)[y * texture.width + x];
                Require(pixel.Equals(expected), "The jersey number was missing or a recycled track kept a previous number.");
            }
            CheckPanel(.583f, .357f, kit.Number);
            CheckPanel(.845f, .363f, kit.Number);
            person.jerseyNumber = 0;
            view.RefreshNumber(kit);
            CheckPanel(.583f, .357f, kit.Jersey);
            CheckPanel(.845f, .363f, kit.Jersey);
        }

        static void VerifyCamera(PlayerView view, PlayerView prefab)
        {
            // An overlapping player is a worst-case clearance fixture. The
            // camera must come back to the same anchor after a reverse seek.
            var other = Object.Instantiate(prefab);
            try
            {
                other.Setup(view.Info, TeamColors.For("LA", false));
                var actors = new[] { view, other };
                foreach (var actor in actors)
                {
                    actor.SetPose(new Vector3(45f, 0f, 30f), 0f);
                    actor.SetFallen(-1f);
                    actor.SetMotion(Vector2.zero, 0, .5f);
                }
                Vector3 eye = view.EyePosition;
                Vector3 Camera() => CameraRig.FirstPersonPosition(view, actors, Vector3.forward);
                var safe = Camera();
                Require(safe.z < eye.z - .2f && safe.y >= eye.y && Vector3.Distance(safe,eye) < .35f,
                    "Player camera did not clear an overlapping helmet.");
                other.SetTracked(false);
                Require(Camera() == eye, "Hidden players displaced the camera.");
                other.SetTracked(true);
                Require(Camera() == safe, "Repeating a contact frame changed camera clearance.");
            }
            finally { other.Dispose(); Object.DestroyImmediate(other.gameObject); }
        }

        static void VerifyPlant(PlayerView view, Transform left)
        {
            // Two renders straddling mid-stance move the tracking root by
            // .16 yd. The planted ankle should stay at one world position.
            var frames = new FrameData[11];
            for (int i = 0; i < frames.Length; i++)
            {
                var state = new PlayerState { nflId = view.Info.nflId, x = 60f + i * .8f, y = 27f, o = 90f, s = 8f };
                frames[i] = new FrameData { frameId = i + 1, players = new[] { state } };
            }
            var timeline = new PlayTimeline(new PlayData
            {
                frameRate = 10, snapFrameId = 1, players = new[] { view.Info }, frames = frames
            });

            Vector3 Ankle(float frame)
            {
                Vector2 xy = timeline.PlayerPosition(0, frame);
                view.SetPose(new Vector3(xy.x, 0f, xy.y), 90f);
                view.SetFallen(-1f);
                view.SetMotion(new Vector2(0f, 8f), timeline.PlayerTravel(0, frame), frame / timeline.FrameRate,
                    carry: 1f, cycles: timeline.PlayerCycles(0, frame), timeline: timeline, player: 0);
                return left.position;
            }

            float mid = 1f / PlayerView.StrideCycles(.8f, 8f);
            Vector3 before = Ankle(mid - .1f), after = Ankle(mid + .1f);
            float slip = Vector3.Distance(before, after);
            Require(slip < .045f, $"Planted cleat slid {slip:F3} yd during support.");
            Ankle(mid + 2f);
            Require(Vector3.Distance(before, Ankle(mid - .1f)) < .003f, "Planted cleat moved on a reverse seek.");

            // A measured right cut should load the outside foot without
            // rewriting the source heading. Film estimates may be filtered.
            for (int i = 5; i < frames.Length; i++)
            {
                frames[i].players[0].x = 64;
                frames[i].players[0].y = 27f - .8f * (i - 5);
            }
            var turn = new PlayTimeline(timeline.Play);
            turn.Motion(0,5,90,out float cut,out _);
            Require(cut > .7f && Mathf.Abs(turn.PoseFacing(0,5)-90f) < .001f,
                "A measured cut lost its outside plant or rewrote the heading.");
            // Force the left support phase at the corner. Check that the
            // outside cleat is wider than the straight-run base and on turf.
            var pivot = turn.PlayerPosition(0, 5);
            var velocity = turn.Motion(0, 5, 90, out _, out float drive);
            view.SetPose(new Vector3(pivot.x, 0, pivot.y), 90f);
            view.SetMotion(velocity, turn.PlayerTravel(0,5), .5f, cut: cut, drive: drive, cycles: 0f,
                timeline: turn, player: 0);
            Require(left.position.z > pivot.y + .16f && left.position.y > .07f && left.position.y < .25f,
                "The cutting foot was not braced on the outside edge.");
            timeline.Play.clipName = "heading jitter";
            foreach (var frame in frames) frame.players[0].oSource = "from_velocity";
            frames[4].players[0].o = 270;
            var filmed = new PlayTimeline(timeline.Play);
            Require(Mathf.Abs(Mathf.DeltaAngle(filmed.PoseFacing(0,3), filmed.PoseFacing(0,4))) <= 39.01f &&
                Mathf.Abs(Mathf.DeltaAngle(filmed.PlayerOrientation(0,4),270)) < .001f,
                "An estimated heading spike turned the body or altered the underlying sample.");
        }

        static void VerifyRecordedContact(PlayerView view, Transform wrist)
        {
            string path = System.IO.Path.Combine(Application.streamingAssetsPath, "plays", "2022090800_2860.json");
            var data = JsonUtility.FromJson<PlayData>(System.IO.File.ReadAllText(path));
            var track = new PlayTimeline(data);
            int runner = track.TackledPlayer;
            int lead = track.Contact.Lead;
            Require(runner >= 0 && lead >= 0 && track.TackleIndex == 83 && !track.Contact.Inferred,
                "The recorded catch and tackle lost their participants.");
            var hit = track.Contact.ImpactAt(runner,81);
            var reply = track.Contact.ImpactAt(lead,81);
            Require(hit.Carrier && !reply.Carrier && hit.Weight > .4f && reply.Weight > .4f &&
                track.Contact.ImpactAt(runner,68).Weight == 0f, "The wrap left the observed contact window.");

            Vector3 Pose(int index, float frame)
            {
                float seconds = track.Contact.Tackle(index,frame,.5f,out float yaw,out float duration,out float wrap);
                Vector2 xy = track.PlayerPosition(index,frame);
                Vector2 speed = track.Motion(index,frame,yaw,out float cut,out float drive);
                Vector3 measured = new(xy.x,0f,xy.y);
                view.SetPose(measured,yaw);
                view.SetFallen(seconds,duration);
                view.SetMotion(speed, track.PlayerTravel(index,frame),frame / track.FrameRate, contact: wrap,
                    carry: index == runner ? 1f : 0f, cut: cut, cycles: track.PlayerCycles(index,frame),
                    drive: drive, timeline: track, player: index);
                Require((view.transform.position-measured).sqrMagnitude < 1e-7f,
                    "A contact pose moved a recorded position.");
                return wrist.position;
            }

            Vector3 hand = Pose(lead,77.5f);
            Pose(runner,81);
            Pose(lead,86);
            Require(Vector3.Distance(hand,Pose(lead,77.5f)) < .004f, "Returning to a wrap changed the hand target.");

            // A missing position must suppress cut and brace cues. The same
            // position may still be shown as an estimate in a film reconstruction.
            var missing = System.Array.Find(data.frames[81].players,s => s.nflId == data.players[runner].nflId);
            missing.trackingStatus = "predicted";
            missing.observed = false;
            var gap = new PlayTimeline(data);
            gap.Motion(runner,81,0,out float bank,out float load);
            gap.Contact.Tackle(lead,81,.5f,out _,out _,out float lostWrap);
            Require(bank == 0 && load == 0 && gap.Contact.ImpactAt(runner,81).Weight == 0 && lostWrap == 0,
                "Missing tracking was used to infer detailed contact or acceleration.");
            Debug.Log("[Hindsight] Checked the measured catch, wrap, finish, reverse seek and tracking gap on play 2860.");
        }

        static void Require(bool valid, string message)
        {
            if (!valid) throw new System.InvalidOperationException(message);
        }
    }
}
