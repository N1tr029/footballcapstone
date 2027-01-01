using System;
using System.Numerics;

namespace Hindsight.Playback
{
    public sealed partial class AthleteMotion
    {
        float apex, halfFlight;
        int launchLeg;

        // Lock the last support foot at takeoff. The drive knee leads
        // the catch and the other boot trails until the descent.
        internal void PlanJump(float arrival,float height)
        {
            if(height<=0) return;
            apex=arrival;
            halfFlight=(float)Math.Sqrt(2*height/ReplayContact.Gravity);
            float start=Clamp(arrival-halfFlight*hz,0,cycles.Length-1);
            int i=(int)start;
            float cycle=cycles[i]+(cycles[Math.Min(i+1,cycles.Length-1)]-cycles[i])*(start-i);
            launchLeg=Sin(Tau*(cycle+.25f))>0 ? -1 : 1;
        }

        Vector3 JumpFoot(int side,Vector3 ankle,float time,float airborne,float load)
        {
            bool drive=side!=launchLeg;
            float strike=drive ? halfFlight : -halfFlight;
            float dt=time-strike;
            float plant=Ease((dt+.105f)/.083f)*Ease((.11f-dt)/.088f);
            float through=drive ? .16f : -.115f;
            float tuck=Ease((time+halfFlight)/.17f)*Ease((halfFlight-time)/.19f);
            var knee=drive ? new Vector3(side*.14f,.455f,.168f) : new Vector3(side*.15f,.27f,-.355f);
            var inAir=Vector3.Lerp(new Vector3(side*.14f,.135f,through),knee,tuck);
            ankle=Vector3.Lerp(ankle,inAir,Math.Max(airborne,load*.56f));
            if(plant==0) return ankle;
            float f=apex+strike*hz;
            var at=At(f);
            var target=Rotate(new Vector3(side*.143f,.092f,through)*stature,at.Heading);
            target+=groundAt!=null ? groundAt(f)-groundAt(SampleFrame) : at.Center-At(SampleFrame).Center;
            target=Rotate(target,-At(SampleFrame).Heading)/stature;
            target.Z=Clamp(target.Z,-.405f,.385f);
            return Vector3.Lerp(ankle,target,plant);
        }

        // These cues are sampled from ReplayContact. The root already includes
        // jump height and the measured heading. Only move joints here.
        internal void Finish(float seconds,float duration,float height,float compression,
            Vector3 opponent,float pressure,float side,bool carrier,bool blocking,
            ReplayContact.FinishKind kind=ReplayContact.FinishKind.None,bool joining=false,bool late=false)
        {
            float time=(SampleFrame-apex)/hz;
            float flight=halfFlight>0 ? Ease((halfFlight-Math.Abs(time)+.09f)/.13f) : 0;
            float lift=halfFlight>0 ? flight : Ease(height/.32f);
            float fall=seconds<0 ? 0 : Clamp(seconds/duration);
            if(Falling) return; // Already in a recorded feet-first slide.
            Falling=fall>0;
            // The carrier loses the base first. The tackler drives with
            // the shoulder, extending the trail leg before coming down.
            float collapse=carrier ? Ease(fall) : Ease((fall-.09f)/.91f);
            float down=carrier ? Ease((fall-.19f)/.81f) : Ease((fall-.035f)/.93f);
            float settle=Ease((seconds-duration)/.21f);
            float wrap=blocking || carrier ? 0 : pressure;
            float hit=blocking ? 0 : pressure*(1-collapse);
            if(lift+compression+collapse+hit<=0) return;
            // Take the load on a bent outside leg during a group stop.
            // The first support drops to a knee and the late arrival stays
            // higher over the pile. Neither copies the lead defender's dive.
            if(joining && fall>0)
            {
                Kneel(fall,side<0 ? -1 : 1,late);
                return;
            }
            bool chase=kind==ReplayContact.FinishKind.Chase;
            bool turn=kind==ReplayContact.FinishKind.SideWrap;
            bool drive=kind==ReplayContact.FinishKind.Drive;
            bool group=kind==ReplayContact.FinishKind.Group;
            // Keep the tackle wrap from being overwritten by the generic
            // hands-to-pads contact pass later in this same sample.
            handFreedom*=1-wrap;

            // Fold the near knee, take the force onto the side of the pads,
            // then let the helmet settle. Preserve which shoulder took the hit.
            float sign=side<0 ? -1 : 1;
            float roll=sign*(carrier ? (turn ? -1.08f : drive ? -.81f : chase ? -.23f : -.59f)
                                     : (turn ? .78f : chase ? .15f : .39f));
            float twist=sign*(turn ? -.69f : drive ? -.41f : chase ? .09f : -.18f)*(carrier ? 1 : -.65f);
            // A runner driven backwards sits on a hip first, while a
            // defender chasing from behind takes the legs and rides forward.
            float buckleTime=Sin(fall*Tau*.5f);
            float pitch=1.36f+.11f*settle;
            var hips=Pose[0];
            // Load the near leg on impact. A defender lowers the pads to
            // wrap, while the carrier pulls away from the contact side.
            hips.Point-=Up*(compression*(time<0 ? .126f : .153f)+hit*(carrier ? .064f : .118f));
            hips.Point=Vector3.Lerp(hips.Point,new Vector3(0,.973f,0),flight);
            var landing=new Vector3(-sign*(turn ? .16f : .07f),.236f-.036f*settle,
                drive && carrier ? -.35f : chase && carrier ? .045f : -.19f);
            if(group && !carrier) landing.Y+=.095f;
            hips.Point=Vector3.Lerp(hips.Point,landing,collapse);
            if(drive && carrier) hips.Point+=new Vector3(-.09f*sign,-.14f,-.17f)*buckleTime;
            if(chase && !carrier) hips.Point+=new Vector3(0,-.11f,.1f)*buckleTime;
            hips.Rotation=Quaternion.Slerp(hips.Rotation,Turn(twist,1.29f,roll),collapse);
            Pose[0]=hips;
            var pads=Pose[1].Rotation*Turn(sign*hit*.105f,hit*(carrier ? .108f : .265f),
                sign*hit*(carrier ? .19f : -.145f));
            pads=Quaternion.Slerp(pads*Turn(0,.14f*compression),Turn(0,-.055f),flight);
            if(drive && carrier) pads*=Turn(-sign*.31f*buckleTime,-.5f*buckleTime,-sign*.37f*buckleTime);
            if(chase && !carrier) pads*=Turn(0,.36f*buckleTime);
            Pose[1]=new Joint(hips.At(Up*.09f),
                Quaternion.Slerp(pads,Turn(twist,pitch,roll),down));
            Pose[2]=new Joint(Pose[1].At(new Vector3(0,.602f,.025f)),
                Quaternion.Slerp(Quaternion.Slerp(Pose[2].Rotation,Turn(0,-.16f),flight),Turn(twist-.42f*sign,1.17f,roll),down));

            for(int s=-1;s<=1;s+=2)
            {
                int i=s<0?3:9;
                var foot=Pose[i+2];
                var ankle=halfFlight>0 && (flight>0 || compression>0)
                    ? JumpFoot(s,foot.Point,time,flight,compression)
                    : Vector3.Lerp(foot.Point,new Vector3(.16f*s,.287f+.063f*s,-.235f),lift);
                // The contact-side knee folds first. Trail the other cleat
                // and let it settle after the pads have reached the turf.
                float near=s*sign>0 ? 1 : 0;
                float fold=Sin(fall*Tau*.5f)*near;
                float buckle=Sin(fall*Tau*.5f);
                if(buckle>0)
                {
                    float trail=carrier ? 1-near : near;
                    var step=new Vector3(s*.23f,.105f+.18f*trail,-.52f*trail+.12f*(1-trail));
                    ankle=Vector3.Lerp(ankle,step,buckle);
                }
                var boot=new Vector3(.231f*s,.225f+.11f*(1-settle)+.19f*fold,
                    -.997f+.064f*s*sign+.17f*fold);
                if(turn && near>0) boot.Z+=.32f;
                if(chase && carrier) boot.Y+=.19f*buckleTime;
                ankle=Vector3.Lerp(ankle,landing+Rotate(boot-landing,twist),collapse);
                var knee=Vector3.Lerp(new Vector3(.16f*s,0,1),new Vector3(.68f*s,-.48f,.07f),collapse);
                Chain(i,hips.At(new Vector3(.117f*s,0,0)),ankle,knee,-Up*.462f,.456f);
                // Rotate the knee out as it approaches the turf, avoiding
                // a discrete change of bend plane on the landing frame.
                float ground=Ease((.23f-Pose[i+1].Point.Y)/.12f);
                if(ground>0)
                    Chain(i,Pose[i].Point,ankle,Vector3.Lerp(knee,new Vector3(s,.08f,.05f),ground),-Up*.462f,.456f);
                var toe=Quaternion.Slerp(foot.Rotation,Turn(s*.09f,s==launchLeg ? .64f : .25f),Ease(height/.17f));
                Pose[i+2].Rotation=Quaternion.Slerp(toe,Turn(s*.18f,1.17f),collapse);

                var shoulder=Pose[1].At(new Vector3(.263f*s,.468f,0));
                var hand=Pose[i+5];
                // Preserve the existing arm when the pads change position.
                var wrist=hand.Point+shoulder-Pose[i+3].Point;
                float high=flight*Ease(1-Math.Abs(time)/.26f);
                wrist=Vector3.Lerp(wrist,shoulder+new Vector3(-s*.158f,.413f,.392f),high);
                // Clamp to the near side of the opponent as their recorded
                // centers cross. Close the hands around the waist.
                var reach=opponent+new Vector3(s*(.315f-.108f*wrap),-.12f+.085f*s*sign,.068f*wrap);
                reach.X=Clamp(reach.X,-.5f,.5f);
                reach.Z=Clamp(reach.Z,.32f,.83f);
                wrist=Vector3.Lerp(wrist,reach,wrap*(1-collapse));
                var brace=new Vector3(.31f*s,.15f,.615f+.08f*s*sign);
                if(!carrier && near>0) brace=new Vector3(.24f*s,.195f,.776f);
                // Keep a carried ball high enough to clear turf and inside
                // the right forearm instead of driving it beneath the runner.
                bool carrying=s>0 && (carrier || Grip>.5f);
                if(carrying) brace=new Vector3(.245f,.235f,.27f);
                float post=carrying ? collapse : Ease((fall-(carrier ? .02f : .24f))/(carrier ? .75f : .7f));
                wrist=Vector3.Lerp(wrist,landing+Rotate(brace-landing,twist),post);
                var bend=Vector3.Lerp(new Vector3(s*(.63f+wrap),-.68f,-1),new Vector3(s,.08f,-.55f),post);
                Chain(i+3,shoulder,wrist,bend,new Vector3(.052f*s,-.34f,0),.293f);
                // Keep the tucked throwing elbow from driving through
                // the ground as the shoulder rolls over the carried ball.
                float prop=Ease((.155f-Pose[i+4].Point.Y)/.095f);
                if(prop>0)
                    Chain(i+3,shoulder,wrist,Vector3.Lerp(bend,new Vector3(.56f*s,.91f,-1),prop),
                        new Vector3(.052f*s,-.34f,0),.293f);
                Pose[i+5].Rotation=Quaternion.Slerp(hand.Rotation,Turn(-s*.34f,-1.33f),collapse);
            }
        }

        void Kneel(float fall,float sign,bool late)
        {
            float u=Ease(fall);
            handFreedom*=1-u;
            var old=Pose[0];
            var hip=Vector3.Lerp(old.Point,new Vector3(-sign*.055f,late ? .65f : .465f,-.13f),u);
            Pose[0]=new Joint(hip,Quaternion.Slerp(old.Rotation,Turn(0,.39f),u));
            Pose[1]=new Joint(Pose[0].At(Up*.09f),Quaternion.Slerp(Pose[1].Rotation,
                Turn(.14f*sign,late ? .82f : 1.03f,-.15f*sign),u));
            Pose[2]=new Joint(Pose[1].At(new Vector3(0,.602f,.025f)),
                Quaternion.Slerp(Pose[2].Rotation,Turn(0,.61f),u));
            for(int i=3;i<=9;i+=6)
            {
                int s=i==3 ? -1 : 1;
                bool plant=s==sign || late;
                var toe=Pose[i+2];
                var target=plant ? new Vector3(s*.31f,.097f,.24f) : new Vector3(s*.245f,.16f,-.475f);
                Chain(i,Pose[0].At(new Vector3(s*.117f,0,0)),Vector3.Lerp(toe.Point,target,u),
                    new Vector3(s*.24f,plant ? .16f : -.56f,1),-Up*.462f,.456f);
                Pose[i+2].Rotation=Quaternion.Slerp(toe.Rotation,Turn(.25f*s,plant ? 0 : 1.06f),u);
                var arm=Pose[1].At(new Vector3(.263f*s,.468f,0));
                var hand=Pose[i+5];
                var reach=Vector3.Lerp(hand.Point+arm-Pose[i+3].Point,
                    new Vector3(s*.22f,late ? .67f : .38f,.67f),u);
                Chain(i+3,arm,reach,new Vector3(.76f*s,-.12f,-1),new Vector3(.052f*s,-.34f,0),.293f);
                Pose[i+5].Rotation=Quaternion.Slerp(hand.Rotation,Turn(-s*.32f,-1.48f),u);
            }
        }

        // Reconnect to the runner's solved rib cage after pad separation,
        // using an elbow outside the near shoulder. Chain limits reach.
        internal void WrapArm(int s,Vector3 target,float weight)
        {
            int i=s<0 ? 6 : 12;
            var wrist=Pose[i+2];
            var shoulder=Pose[i].Point;
            float reach=(target-shoulder).Length();
            weight*=Ease((1.37f-reach)/.49f);
            if(weight<=0) return;
            target.Y=Math.Max(.125f,target.Y);
            var hint=Vector3.Lerp(Pose[i+1].Point-shoulder,new Vector3(.77f*s,.12f,-.41f),weight);
            Chain(i,shoulder,Vector3.Lerp(wrist.Point,target,weight),hint,new Vector3(.052f*s,-.34f,0),.293f);
            Pose[i+2].Rotation=Quaternion.Slerp(wrist.Rotation,Pose[i+1].Rotation,weight*.76f);
        }
    }
}
