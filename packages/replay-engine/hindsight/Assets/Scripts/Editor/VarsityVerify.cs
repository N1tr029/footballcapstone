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
            VerifyGait();
            VerifyMoves();
            VerifyDelivery();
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

        static void VerifyGait()
        {
            VerifyBalance();
            // Exercise the actual solver at film and high-rate sampling.
            // A sprint needs a high recovery knee, a trailing heel and
            // opposing hip and shoulder rotation, without floating plants.
            foreach(int hz in new[]{10,48})
            {
                var samples=new AthleteMotion.Sample[3*hz];
                for(int i=0;i<samples.Length;i++)
                    samples[i].Center=System.Numerics.Vector3.UnitZ*(8f*i/hz);
                var run=new AthleteMotion(samples,hz,0,false,7);
                float high=0,heel=0;
                int plants=0;
                for(int i=0;i<96;i++)
                {
                    run.Solve(hz*(1+i/96f));
                    var p=run.Pose;
                    high=Math.Max(high,p[4].Point.Y);
                    heel=Math.Max(heel,p[5].Point.Y);
                    if(p[5].Point.Y<.097f) plants++;
                    if(p[5].Point.Z<-.38f && p[11].Point.Z>.38f)
                        Require(p[6].Point.Z>p[12].Point.Z && p[3].Point.Z<p[9].Point.Z,
                            "Sprint lost opposing shoulder and hip rotation.");
                }
                Require(high>.8f && heel>.55f && plants>5, "Sprint lost knee drive or foot contact.");
                // A long stride at the edge of a pan can exceed the gait
                // filter's speed cap. Check world travel during recovery as
                // well as stability while a boot is on the ground.
                System.Numerics.Vector3 Ground(float f) => System.Numerics.Vector3.UnitZ*(12f*f/hz);
                for(int i=0;i<samples.Length;i++) samples[i].Center=Ground(i);
                var sprint=new AthleteMotion(samples,hz,0,false,7,groundAt:Ground);
                foreach(int boot in new[]{5,11})
                {
                    var last=System.Numerics.Vector3.Zero;
                    int planted=0;
                    for(int i=0;i<=60;i++)
                    {
                        float f=hz*(1+i/60f);
                        sprint.Solve(f);
                        var position=Ground(f)+sprint.Pose[boot].Point;
                        float travel=(position-last).Length();
                        Require(i==0 || travel<.45f,"A sprinting leg snapped through its swing.");
                        if(i>0 && position.Y<.10f && last.Y<.10f && travel<.03f) planted++;
                        last=position;
                    }
                    Require(planted>0,"The sprint had no grounded plant.");
                }
            }
            var stance=new AthleteMotion.Sample[20];
            for(int i=0;i<stance.Length;i++) stance[i].Defense=true;
            var line=new AthleteMotion(stance,10,10,true,3);
            line.Solve(4);
            var pose=line.Pose;
            Require(Math.Min(pose[8].Point.Y,pose[14].Point.Y)<.4f &&
                    Math.Max(pose[8].Point.Y,pose[14].Point.Y)>.48f,
                "Down lineman lost the staggered three-point stance.");
        }

        static void VerifyBalance()
        {
            foreach(int hz in new[]{10,24,60})
            {
                var samples=new AthleteMotion.Sample[hz*3];
                for(int i=0;i<samples.Length;i++)
                {
                    float t=(float)i/hz;
                    float jitter=.027f*(float)Math.Sin(2*Math.PI*4*t);
                    samples[i].Center=new System.Numerics.Vector3(jitter,0,Math.Max(0,t-1)*3.6f);
                    samples[i].Defense=true;
                }
                var db=new AthleteMotion(samples,hz,hz,false,8);
                db.Solve(.5f*hz);
                var body=db.Pose[2].Point-db.Pose[0].Point;
                for(int i=30;i<=60;i++)
                {
                    db.Solve(i*hz/60f);
                    var pose=db.Pose;
                    Require(Math.Max(pose[5].Point.Y,pose[11].Point.Y)<.104f &&
                        (pose[2].Point-pose[0].Point-body).Length()<.025f,
                        "Box wobble or future motion shook a set defender.");
                    Require(pose[0].Point.Y<.86f && pose[11].Point.X-pose[5].Point.X>.36f,
                        "A set defender stood up or narrowed the base.");
                }
                // Looking across the field cannot turn a sprint into a
                // succession of short sideways hops.
                for(int i=0;i<samples.Length;i++)
                    samples[i]=new AthleteMotion.Sample { Center=System.Numerics.Vector3.UnitX*(7.5f*i/hz) };
                var route=new AthleteMotion(samples,hz,0,false,5);
                float reach=0,drive=0;
                for(int i=60;i<120;i++)
                {
                    route.Solve(i*hz/60f);
                    var pose=route.Pose;
                    drive=Math.Max(drive,pose[4].Point.Y);
                    reach=Math.Max(reach,pose[5].Point.X-pose[11].Point.X);
                }
                Require(drive>.76f && reach>.57f,"The runner's feet did not open into travel.");
            }
        }

        static void VerifyDelivery()
        {
            // A 10 Hz track must still drive a sub-frame kinetic chain. Test
            // seeking across the release in both directions and at other rates.
            foreach(int hz in new[]{10,24,30,48,60})
            {
                int release=2*hz;
                var samples=new AthleteMotion.Sample[3*hz];
                for(int i=0;i<samples.Length;i++)
                {
                    samples[i].Center=System.Numerics.Vector3.UnitZ*(2f*i/hz);
                    samples[i].Carry=i<=release ? 1 : 0;
                    samples[i].ReceivingSnap=true;
                }
                var qb=new AthleteMotion(samples,hz,0,false,13,delivery:release);
                var positions=new System.Numerics.Vector3[91];
                for(int i=0;i<positions.Length;i++)
                {
                    float dt=(i-60)/60f;
                    qb.Solve(release+hz*dt,i<=60 ? 1 : 0);
                    var p=qb.Pose;
                    positions[i]=qb.Pocket;
                    Require(Math.Abs((p[13].Point-p[12].Point).Length()-.344f)<.001f &&
                            Math.Abs((p[14].Point-p[13].Point).Length()-.293f)<.001f,
                        "The throwing arm changed length.");
                    if(i>0 && i<=60)
                        Require((positions[i]-positions[i-1]).Length()<.42f,"The grip teleported.");
                    if(i==55) Require(p[13].Point.Z>p[14].Point.Z,"Wrist led the loaded elbow.");
                    if(i==60)
                        Require(qb.Pocket.Z>.4f && qb.Pocket.Y>1.82f && qb.Pocket.X>.06f &&
                                p[5].Point.Z>p[11].Point.Z+.37f && p[5].Point.Y<.11f,
                            "Release missed its front plant or crossed the helmet.");
                    if(i==71) Require(p[14].Point.X<0,"The throwing hand stopped at release.");
                }
                for(int i=90;i>=0;i--)
                {
                    qb.Solve(release+hz*((i-60)/60f),i<=60 ? 1 : 0);
                    Require((positions[i]-qb.Pocket).Length()<1e-5f,"Pass depended on seek direction.");
                }
            }
        }

        static void VerifyMoves()
        {
            foreach(int rate in new[]{10,24,30,48,60})
            {
                AthleteMotion Make(float x,float z,bool defense=false,bool line=false,
                    int slide=-1,int seed=3)
                {
                    var track=new AthleteMotion.Sample[4*rate];
                    for(int i=0;i<track.Length;i++)
                    {
                        float t=(float)i/rate;
                        track[i].Center=new System.Numerics.Vector3(x*t,0,z*t);
                        track[i].Defense=defense;
                        if(!line || t<.7f || t>2.6f) continue;
                        track[i].Press=1;
                        track[i].PartnerPlusOne=7;
                    }
                    return new AthleteMotion(track,rate,0,line,seed,slide:slide);
                }
                var walk=Make(0,1.25f);
                var run=Make(0,4.25f);
                var pedal=Make(0,-2.6f,true);
                var shuffle=Make(2.6f,0,true);
                var rush=Make(0,0,true,true);
                var set=Make(0,0,false,true);
                var other=Make(0,0,true,true,seed:9);
                float lift=0, min=1, variation=0, walkHeight=0, runHeight=0;
                float drift=0;
                int planted=0;
                var previous=System.Numerics.Vector3.Zero;
                int footContacts=0;
                for(int i=0;i<120;i++)
                {
                    float f=(1+i/120f)*rate;
                    shuffle.Solve(f);
                    pedal.Solve(f);
                    walk.Solve(f);
                    run.Solve(f);
                    rush.Solve(f);
                    set.Solve(f);
                    other.Solve(f);
                    var feet=shuffle.Pose;
                    Require(pedal.Pose[5].Point.X<0 && pedal.Pose[11].Point.X>0 &&
                        Math.Max(pedal.Pose[5].Point.Y,pedal.Pose[11].Point.Y)<.25f,
                        "Retreat should use low alternating steps.");
                    Require(feet[5].Point.X<-.063f && feet[11].Point.X>.063f &&
                        Math.Max(feet[5].Point.Y,feet[11].Point.Y)<.22f,"Shuffle crossed or hopped.");
                    var boot=feet[5].Point+System.Numerics.Vector3.UnitX*(2.6f*f/rate);
                    if(i>0 && previous.Y<.098f && boot.Y<.098f)
                    {
                        drift+=(boot-previous).Length()*120;
                        planted++;
                    }
                    previous=boot;
                    if(Math.Min(feet[5].Point.Y,feet[11].Point.Y)<.105f) footContacts++;
                    walkHeight=Math.Max(walkHeight,walk.Pose[5].Point.Y);
                    runHeight=Math.Max(runHeight,run.Pose[5].Point.Y);
                    Require(rush.Pose[2].Point.Z>set.Pose[2].Point.Z+.08f,"Rusher lost forward pad leverage.");
                    lift=Math.Max(lift,rush.Pose[5].Point.Y);
                    min=Math.Min(min,rush.Pose[5].Point.Y);
                    variation=Math.Max(variation,Math.Abs(rush.Pose[5].Point.Y-other.Pose[5].Point.Y));
                    Require(rush.Pose[8].Point.Z>rush.Pose[6].Point.Z+.33f,"Lost a sustained two-hand drive.");
                }
                Require(runHeight>walkHeight+.1f && footContacts>92,"Stride selection lost gait or ground support.");
                Require(planted>30 && drift/planted<.09f,"The hip pulled the planted cleat across the turf.");
                Require(lift-min>.052f && variation>.021f,"Drive feet stopped or marched in unison.");
                rush.Solve(3*rate);
                Require(rush.Pose[8].Point.Z<rush.Pose[6].Point.Z+.25f,"Held a released opponent.");
                var slide=Make(0,2,slide:2*rate);
                slide.Solve(2*rate);
                Require(slide.Pose[0].Point.Y<.26f && slide.Pose[5].Point.Z>.72f &&
                    slide.Pose[2].Point.Z<0 && slide.Pose[4].Point.Y>.11f,"Slide did not land feet first.");
                for(int i=0;i<80;i++)
                {
                    float f=rate*(1+i/60f);
                    shuffle.Solve(f);
                    var saved=shuffle.Pose[5].Point;
                    shuffle.Solve(0);
                    shuffle.Solve(f);
                    Require((shuffle.Pose[5].Point-saved).Length()<1e-5f,"Shuffle drifted when seeking.");
                }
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
