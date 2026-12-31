using System;
using System.Numerics;

namespace Hindsight.Playback
{
    public sealed partial class AthleteMotion
    {
        // These cues are sampled from ReplayContact. The root already includes
        // jump height and the measured heading. Only move joints here.
        internal void Finish(float seconds,float duration,float height,float compression,
            Vector3 opponent,float pressure,float side,bool carrier,bool blocking)
        {
            float lift=Ease(height/.32f);
            float fall=seconds<0 ? 0 : Clamp(seconds/duration);
            Falling=fall>0;
            float collapse=Ease(fall);
            float down=Ease((fall-.18f)/.82f);
            float settle=Ease((seconds-duration)/.21f);
            float wrap=blocking || carrier ? 0 : pressure;
            if(lift+compression+collapse+wrap<=0) return;

            // Fold the near knee, take the force onto the side of the pads,
            // then let the helmet settle. Preserve which shoulder took the hit.
            float sign=side<0 ? -1 : 1;
            float roll=sign*(carrier ? -.24f : .20f);
            float pitch=1.36f+.11f*settle;
            var hips=Pose[0];
            hips.Point-=Up*(compression*.085f);
            hips.Point=Vector3.Lerp(hips.Point,new Vector3(-sign*.07f,.236f-.036f*settle,-.19f),collapse);
            hips.Rotation=Quaternion.Slerp(hips.Rotation,Turn(0,1.29f,roll),collapse);
            Pose[0]=hips;
            Pose[1]=new Joint(hips.At(Up*.09f),
                Quaternion.Slerp(Pose[1].Rotation,Turn(0,pitch,roll),down));
            Pose[2]=new Joint(Pose[1].At(new Vector3(0,.602f,.025f)),
                Quaternion.Slerp(Pose[2].Rotation,Turn(-.42f*sign,1.17f,roll),down));

            for(int s=-1;s<=1;s+=2)
            {
                int i=s<0?3:9;
                var foot=Pose[i+2];
                var ankle=Vector3.Lerp(foot.Point,new Vector3(.16f*s,.287f+.063f*s,-.235f),lift);
                ankle=Vector3.Lerp(ankle,new Vector3(.231f*s,.178f+.135f*(1-settle),-.997f+.064f*s*sign),collapse);
                var knee=Vector3.Lerp(new Vector3(.16f*s,0,1),new Vector3(.68f*s,-.48f,.07f),collapse);
                Chain(i,hips.At(new Vector3(.117f*s,0,0)),ankle,knee,-Up*.462f,.456f);
                // Avoid a shin below the field during the last part of the roll.
                if(Pose[i+1].Point.Y<.11f)
                    Chain(i,Pose[i].Point,ankle,new Vector3(s,.08f,.05f),-Up*.462f,.456f);
                Pose[i+2].Rotation=Quaternion.Slerp(foot.Rotation,Turn(s*.18f,1.17f),collapse);

                var shoulder=Pose[1].At(new Vector3(.263f*s,.468f,0));
                var hand=Pose[i+5];
                var wrist=hand.Point;
                var reach=opponent+new Vector3(s*.27f,-.13f,.13f);
                wrist=Vector3.Lerp(wrist,reach,wrap*(1-collapse));
                var brace=new Vector3(.31f*s,.132f,.615f);
                // Keep a carried ball high enough to clear turf and inside
                // the right forearm instead of driving it beneath the runner.
                if(s>0 && (carrier || Grip>.5f)) brace=new Vector3(.245f,.235f,.27f);
                wrist=Vector3.Lerp(wrist,brace,collapse);
                var bend=Vector3.Lerp(new Vector3(s*.63f,-.68f,-1),new Vector3(s,.08f,-.55f),collapse);
                Chain(i+3,shoulder,wrist,bend,new Vector3(.052f*s,-.34f,0),.293f);
                Pose[i+5].Rotation=Quaternion.Slerp(hand.Rotation,Turn(-s*.34f,-1.33f),collapse);
            }
        }
    }
}
