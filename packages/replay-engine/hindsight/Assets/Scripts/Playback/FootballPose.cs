using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>Football-specific adjustments on top of a freshly sampled humanoid pose.
    /// World targets are in yards. Only the skeleton moves, never the tracking root.</summary>
    sealed class FootballPose
    {
        readonly Transform root, hips, spine, head;
        readonly Limb leftArm, rightArm, leftLeg, rightLeg;
        readonly Transform leftToe, rightToe;
        public Vector3 BallPosition { get; private set; }
        public Quaternion BallRotation { get; private set; }
        public float EyeHeight => head.position.y + .10f - root.position.y;
        public Vector3 Head => head.position;

        public FootballPose(Animator animator, Transform root)
        {
            this.root = root;
            hips = animator.GetBoneTransform(HumanBodyBones.Hips);
            spine = animator.GetBoneTransform(HumanBodyBones.Spine);
            head = animator.GetBoneTransform(HumanBodyBones.Head);
            leftArm = new Limb(animator, HumanBodyBones.LeftUpperArm, HumanBodyBones.LeftLowerArm, HumanBodyBones.LeftHand);
            rightArm = new Limb(animator, HumanBodyBones.RightUpperArm, HumanBodyBones.RightLowerArm, HumanBodyBones.RightHand);
            leftLeg = new Limb(animator, HumanBodyBones.LeftUpperLeg, HumanBodyBones.LeftLowerLeg, HumanBodyBones.LeftFoot);
            rightLeg = new Limb(animator, HumanBodyBones.RightUpperLeg, HumanBodyBones.RightLowerLeg, HumanBodyBones.RightFoot);
            leftToe = animator.GetBoneTransform(HumanBodyBones.LeftToes);
            rightToe = animator.GetBoneTransform(HumanBodyBones.RightToes);
        }

        // Analytic two-bone IK. The pole points toward the intended elbow/knee.
        // Preserve each segment's length even for a target just outside its reach.
        readonly struct Limb
        {
            public readonly Transform Start, End;
            readonly Transform joint;

            public Limb(Animator a, HumanBodyBones first, HumanBodyBones second, HumanBodyBones last)
            {
                Start = a.GetBoneTransform(first);
                joint = a.GetBoneTransform(second);
                End = a.GetBoneTransform(last);
            }

            // Allow a small pelvis drop instead of straightening the knee past
            // the leg's reach as the support point travels behind the hips.
            public float Compression(PlayTimeline.FootPlant plant)
            {
                if (plant.Weight <= 0f) return 0f;
                Vector3 gap = Start.position - plant.Ankle;
                float reach = (joint.position - Start.position).magnitude + (End.position - joint.position).magnitude - .012f;
                float height = Mathf.Sqrt(Mathf.Max(0f, reach * reach - gap.x * gap.x - gap.z * gap.z));
                return Mathf.Clamp(gap.y - height, 0f, .115f) * plant.Weight;
            }

            public void Solve(Vector3 target, Vector3 pole, float weight, bool preserveFoot = false)
            {
                if (weight <= 0f) return;
                Vector3 upper = joint.position - Start.position;
                Vector3 lower = End.position - joint.position;
                Vector3 axis = target - Start.position;
                float a = upper.magnitude, b = lower.magnitude;
                float length = Mathf.Clamp(axis.magnitude, Mathf.Abs(a - b) + .005f, a + b - .002f);
                axis.Normalize();
                Vector3 bend = Vector3.ProjectOnPlane(pole, axis).normalized;
                if (bend.sqrMagnitude < .5f) return;

                float along = (a * a - b * b + length * length) / (2f * length);
                Vector3 first = axis * along + bend * Mathf.Sqrt(Mathf.Max(0f, a * a - along * along));
                Quaternion foot = End.rotation;
                Quaternion oldUpper = Start.localRotation, oldLower = joint.localRotation;
                Start.rotation = Quaternion.FromToRotation(upper, first) * Start.rotation;
                joint.rotation = Quaternion.FromToRotation(End.position - joint.position, axis * length - first) * joint.rotation;
                Start.localRotation = Quaternion.Slerp(oldUpper, Start.localRotation, weight);
                joint.localRotation = Quaternion.Slerp(oldLower, joint.localRotation, weight);
                if (preserveFoot) End.rotation = foot;
            }
        }

        public void Apply(Vector2 velocity, float cycles, float falling, float landing, bool lineman, bool passer,
            float contact, float carry, float jump, float reach, float cut, float release, float drive,
            PlayTimeline.FootPlant leftPlant, PlayTimeline.FootPlant rightPlant, ReplayContact.Impact impact, float compression)
        {
            float speed = velocity.magnitude;
            float standing = 1f - falling;
            float ready = (1f - Mathf.InverseLerp(.15f, 2f, speed)) * standing * (1f - jump);
            float lateral = velocity.x / Mathf.Max(.2f, speed);
            float shuffle = Mathf.InverseLerp(.55f, .95f, Mathf.Abs(lateral))
                * Mathf.InverseLerp(.2f, 1.5f, speed) * (1f - Mathf.InverseLerp(3.5f, 6f, speed)) * standing;
            float meet = impact.Weight * standing;
            float shield = impact.Carrier ? meet : 0f;
            float brace = Mathf.Max(contact * standing, .74f * meet);
            float crouch = Mathf.Max(ready * (lineman ? 1f : passer ? .3f : .55f), Mathf.Max(shuffle * .78f, brace));
            crouch = Mathf.Max(crouch, .82f * compression * standing);
            float strideWeight = standing * (1f - jump);
            float lean = Mathf.Clamp(cut + lateral * .22f - .28f * impact.Side * meet, -1f, 1f) * strideWeight;
            float acceleration = drive * strideWeight;
            float braking = Mathf.Max(0f, -acceleration);
            float sprint = Mathf.InverseLerp(3.25f, 7.6f, velocity.y) * standing;
            float running = Mathf.InverseLerp(1.25f, 4.6f, speed) * standing * (1f - shuffle);
            float block = impact.Blocking ? Mathf.Min(meet, contact) : 0f;
            float plantWeight = strideWeight * (1f - .45f * Mathf.Max(0, brace - block));
            float load = Mathf.Max(Mathf.Abs(lean), braking);
            float travelBias = Mathf.InverseLerp(-.35f, .15f, velocity.y / Mathf.Max(.2f, speed));
            float turn = lateral * Mathf.InverseLerp(.5f, 3f, speed) * (1f - shuffle)
                * Mathf.Lerp(-40f, 57f, travelBias) * standing;
            float pitch = 26f * crouch + 7f * brace + 6f * load - 7f * reach
                + 10f * acceleration + 4f * sprint;
            Vector3 forward = root.forward, right = root.right, up = Vector3.up;

            // Keep the boot sole on the field, allowing the brief flight between
            // sprint footfalls. The root may itself be airborne during a hurdle.
            float floor = root.position.y;
            float sole = Mathf.Min(leftLeg.End.position.y, rightLeg.End.position.y) - .14f;
            if (leftToe && rightToe)
                sole = Mathf.Min(sole, Mathf.Min(leftToe.position.y, rightToe.position.y) - .029f);
            float flight = .065f * Mathf.InverseLerp(3f, 7f, speed);
            float lift = Mathf.Clamp(floor - sole, -.32f, .18f);
            if (lift < 0) lift = Mathf.Min(0f, lift + flight);
            // A prone shoulder and helmet, not the kicking feet, define the floor.
            float down = falling * Mathf.InverseLerp(.68f, .34f, head.position.y - floor);
            float turf = floor + .155f - Mathf.Min(hips.position.y, head.position.y);
            hips.position += up * (Mathf.Lerp(lift * standing, turf, down) - .155f * crouch)
                - forward * (.095f * crouch) + right * (.055f * lean);

            // Sit into the cut and drive off the cleat opposite the exit lane.
            float outsidePlant = Mathf.Max(lean,0) * leftPlant.Weight + Mathf.Max(-lean,0) * rightPlant.Weight;
            hips.position -= up * (.076f * load + .055f * outsidePlant) + forward * (.064f * braking);
            hips.position -= up * (Mathf.Max(leftLeg.Compression(leftPlant), rightLeg.Compression(rightPlant)) * plantWeight);

            // The carrier lands on the outside shoulder. The tackler bears
            // down from the other side, avoiding a head-on stack of helmets.
            float ground = Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(.18f, .68f, landing));
            // Use the approach shoulder throughout the fall. Contact side is
            // sampled at first engagement, so a crossover cannot flip the pose.
            float shoulder = !impact.Blocking && Mathf.Abs(impact.Side) > .18f ? -Mathf.Sign(impact.Side) : 1f;
            float roll = ground * shoulder * (carry > .5f ? -24f : 19f);
            hips.position += right * (.115f * ground * shoulder) + up * (.095f * contact * ground);
            // Give colliding helmets clearance, and keep the torso directed
            // toward the opponent while the measured hips and heading stay put.
            float crowd = block * Mathf.InverseLerp(.96f, .44f,
                Vector3.ProjectOnPlane(impact.Opponent - root.position, up).magnitude);
            hips.position -= forward * (.095f * crowd);
            pitch -= 11f * crowd;
            hips.rotation = Quaternion.AngleAxis(roll - 4f * lean, forward)
                * Quaternion.AngleAxis(turn, up) * hips.rotation;
            spine.rotation = Quaternion.AngleAxis(pitch, right) * Quaternion.AngleAxis(-14f * lean, forward)
                * Quaternion.AngleAxis(-turn * .72f + 16f * release + 8f * lean - 13f * impact.Side * shield + 16f * impact.Side * block, up) * spine.rotation;
            head.rotation = Quaternion.AngleAxis(-pitch * .78f - 8f * reach, right)
                * Quaternion.AngleAxis(13f * lean, forward) * Quaternion.AngleAxis(-turn * .28f, up) * head.rotation;

            float wave = cycles * Mathf.PI * 2f;
            float stride = Mathf.Sin(wave) * shuffle * Mathf.Sign(lateral);
            float step = Mathf.Cos(wave) * shuffle;
            Feet(leftLeg, -1f, stride, step, crouch, jump, lean);
            Feet(rightLeg, 1f, stride, step, crouch, jump, lean);
            Support(leftLeg, leftToe, -1f, leftPlant);
            Support(rightLeg, rightToe, 1f, rightPlant);
            ClearTurf(leftLeg,leftToe,-1f);
            ClearTurf(rightLeg,rightToe,1f);
            if (ground > 0f)
            {
                Trail(leftLeg, leftToe, -1f);
                Trail(rightLeg, rightToe, 1f);
            }

            // Use the actual shoulder frame so the football rolls with the torso
            // while the opposite arm pumps, protects the ball or breaks the fall.
            Vector3 shoulders = (leftArm.Start.position + rightArm.Start.position) * .5f;
            Vector3 across = (rightArm.Start.position - leftArm.Start.position).normalized;
            Vector3 front = Vector3.Cross(across, shoulders - hips.position).normalized;
            Vector3 high = Vector3.Cross(front, across);
            float twoHands = passer ? carry * (1f - Mathf.InverseLerp(2f, 5f, speed)) * standing * (1f - release) : 0f;
            float tuck = Mathf.Max(carry, Mathf.Max(reach, release));
            Vector3 socket = new(.19f, -.20f - .02f * sprint, .18f);
            socket = Vector3.Lerp(socket, new Vector3(.205f, -.155f, .125f), ground);
            socket = Vector3.Lerp(socket, new Vector3(.045f, -.125f, .32f), twoHands);
            socket = Vector3.Lerp(socket, new Vector3(0, .025f + .26f * jump, .48f), reach);
            socket = Vector3.Lerp(socket, new Vector3(.275f, .32f, .14f), release);
            BallPosition = shoulders + across * socket.x + high * socket.y + front * socket.z;
            BallPosition = new Vector3(BallPosition.x, Mathf.Max(floor + .115f, BallPosition.y), BallPosition.z);
            BallRotation = Quaternion.LookRotation(front, high) * Quaternion.Euler(-20f, -14f, 0f);

            float guard = Mathf.Max(ready, Mathf.Max(shuffle, brace)) * (1f - tuck);
            Arms(leftArm, -1f, Mathf.Max(reach, Mathf.Max(twoHands, carry * Mathf.Max(falling, shield))), guard);
            Arms(rightArm, 1f, tuck, guard);

            // Pelvis compression on a cut also lowers the swinging boot.
            // Keep the sole clear without modifying the other planted foot.
            void ClearTurf(Limb leg, Transform toe, float side)
            {
                if (standing < .7f) return;
                float sole = leg.End.position.y - .126f;
                if (toe) sole = Mathf.Min(sole, toe.position.y - .024f);
                if (sole < floor)
                    leg.Solve(leg.End.position + up * (floor - sole),
                        forward + right * (.2f * side), Mathf.InverseLerp(.7f,1f,standing),true);
            }

            void Support(Limb leg, Transform toe, float side, PlayTimeline.FootPlant plant)
            {
                float weight = plant.Weight * plantWeight;
                if (weight <= 0f) return;
                Vector3 pole = plant.Forward + right * (.20f * side);
                leg.Solve(plant.Ankle, pole, weight, true);
                if (!toe) return;
                Vector3 axis = plant.Forward - up * .68f;
                Quaternion align = Quaternion.FromToRotation(toe.position - leg.End.position, axis);
                leg.End.rotation = Quaternion.Slerp(Quaternion.identity, align, weight) * leg.End.rotation;
            }

            void Feet(Limb leg, float side, float spread, float strideLift, float bend, float airborne, float bank)
            {
                float weight = Mathf.Max(Mathf.InverseLerp(0f, .40f, bend), airborne);
                if (weight <= 0) return;
                Vector3 planted = new(side * (.22f + .15f * spread) - .05f * bank,
                    .14f + .11f * Mathf.Max(0f, strideLift * side), -.08f * side);
                Vector3 raised = side < 0 ? new Vector3(-.15f, .57f, .27f) : new Vector3(.17f, .4f, -.36f);
                Vector3 goal = root.TransformPoint(Vector3.Lerp(planted, raised, airborne));
                leg.Solve(goal, forward + side * .3f * right, weight, true);
                Transform toe = side > 0 ? rightToe : leftToe;
                if (toe != null)
                {
                    Vector3 boot = toe.position - leg.End.position;
                    Vector3 point = forward + right * (.2f * side) - up * .68f;
                    leg.End.rotation = Quaternion.Slerp(Quaternion.identity,
                        Quaternion.FromToRotation(boot, point), weight * (1f - airborne)) * leg.End.rotation;
                }
            }

            // A braced leg trails almost straight while the other knee folds
            // out. Blend at impact and let that cleat come down after the hips.
            void Trail(Limb leg, Transform toe, float side)
            {
                bool bent = (side * shoulder > 0) == (carry > .5f);
                float kick = Mathf.Sin(Mathf.PI * Mathf.InverseLerp(.45f, 1f, landing));
                float height = .125f + (bent ? .27f : .07f) * kick + (bent ? .075f : 0f);
                float drop = leg.Start.position.y - floor - height;
                float length = bent ? .69f : .955f;
                float depth = Mathf.Sqrt(Mathf.Max(.015f, length * length - drop * drop));
                Vector3 target = leg.Start.position - forward * depth - up * drop + side * right * (bent ? .32f : .095f);
                leg.Solve(target, side * right - up * .085f + forward * .32f, ground);
                if (toe == null) return;
                Vector3 boot = toe.position - leg.End.position;
                Vector3 point = -forward + right * (.32f * side) - up * .44f;
                leg.End.rotation = Quaternion.Slerp(Quaternion.identity, Quaternion.FromToRotation(boot, point), ground) * leg.End.rotation;
            }

            void Arms(Limb arm, float side, float holding, float guarding)
            {
                float wrap = contact * (1f - carry);
                float pump = (.45f + .28f * sprint) * running * (1f - jump);
                float weight = Mathf.Max(Mathf.Max(ground, pump), Mathf.Max(holding, Mathf.Max(guarding, wrap)));
                if (weight <= 0f) return;
                Vector3 guardHand = shoulders + across * (side * .24f) - high * .33f + front * .22f;
                Vector3 wrapHand = shoulders + across * (side * .21f) - high * .09f + front * .45f;
                if (block > 0f)
                {
                    // Stagger the two sets of hands across the opposing chest
                    // pad. Aim at a shared target in field space before IK limits
                    // the reach, so both players react to the same pressure.
                    Vector3 normal = Vector3.ProjectOnPlane(impact.Opponent - root.position, up).normalized;
                    Vector3 edge = Vector3.Cross(up, normal);
                    float span = impact.OutsideHands ? .245f : .13f;
                    Vector3 pad = impact.Opponent - normal * .22f + edge * (side * span)
                        + up * (impact.OutsideHands ? .045f : -.05f);
                    wrapHand = Vector3.Lerp(wrapHand, pad, block);
                }
                else if (meet > 0 && !impact.Carrier)
                {
                    // Enter with open hands, then close around the waist.
                    Vector3 waist = impact.Opponent + right * (side * (.34f - .13f * meet)) + forward * .065f;
                    wrapHand = Vector3.Lerp(wrapHand,waist,meet);
                }
                Vector3 grip = BallPosition + across * (.105f * side) - front * .055f - high * .045f;
                // Drive a bent free arm opposite the supporting leg. The wrist
                // moves toward the midline on the forward stroke, clearing pads.
                float swing = -side * Mathf.Sin(wave) * Mathf.Lerp(-.7f, 1f, travelBias);
                Vector3 pumpHand = shoulders + across * (side * (.255f - .045f * swing))
                    + high * (-.225f + .135f * swing) + front * (.15f + .26f * swing);
                Vector3 free = Vector3.Lerp(pumpHand, guardHand, Mathf.Max(guarding, 1f - running));
                float balance = Mathf.Max(0f, -side * lean) * running * (1f - brace);
                Vector3 counter = shoulders + across * (side * .46f) - high * .28f + front * .15f;
                free = Vector3.Lerp(free,counter,balance);
                Vector3 wrist = Vector3.Lerp(Vector3.Lerp(free, wrapHand, wrap), grip, holding);
                Vector3 pole = across * (side * .58f) - high * .85f - front * (.5f + pump * .65f);
                if (ground > 0f)
                {
                    // The prone chest points into the grass. Bring a free hand
                    // forward to brace the landing, while the carrier protects the ball.
                    Vector3 plant = arm.Start.position + forward * .31f + right * (side * .095f);
                    Vector3 wrapTarget = shoulders + forward * .37f + right * (side * .17f);
                    plant = Vector3.Lerp(plant, wrapTarget, wrap * (1f - landing * .55f));
                    plant.y = floor + .11f;
                    Vector3 bottom = Vector3.Lerp(plant, grip, holding);
                    bottom.y = Mathf.Max(floor + .12f, bottom.y);
                    wrist = Vector3.Lerp(wrist, bottom, ground);
                    pole = Vector3.Lerp(pole, right * side + up * .08f - forward * .35f, ground);
                }
                arm.Solve(wrist, pole, weight);
            }
        }
    }
}
