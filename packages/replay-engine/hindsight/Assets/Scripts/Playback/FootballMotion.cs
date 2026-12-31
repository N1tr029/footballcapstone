using UnityEngine;
using UnityEngine.Animations;
using UnityEngine.Playables;

namespace Hindsight.Playback
{
    /// <summary>
    /// Samples the prefab's own humanoid clips on a manual clock. All inputs come from
    /// the current sample, including cumulative stride count. This keeps a backward
    /// scrub, an instant seek and a full-speed play at the same frame identical.
    /// </summary>
    sealed class FootballMotion
    {
        enum Take { Idle, Walk, Jog, Sprint, Retreat, Backpedal, Fall }
        static readonly string[] Names =
        {
            "Idle", "Walking", "Jogging", "Fast Run", "Walking Backwards", "Jog Backward", "Fall Flat"
        };

        readonly AnimationClipPlayable[] takes = new AnimationClipPlayable[Names.Length];
        readonly float[] duration = new float[Names.Length];
        PlayableGraph graph;
        AnimationMixerPlayable mixer;

        public bool IsValid => graph.IsValid();

        public FootballMotion(Animator animator)
        {
            if (animator.runtimeAnimatorController == null || !animator.isHuman) return;
            AnimationClip[] clips = animator.runtimeAnimatorController.animationClips;
            if (!System.Array.Exists(clips, c => c != null && c.name == Names[0])) return;

            // A culled animator otherwise returns the last visible wrist when the
            // camera moves into the carrier's helmet or when seeking across the field.
            // Detach the automatic controller after taking its clips. Otherwise
            // Mecanim's normal update writes Idle over the manual graph's pose
            // between Update and rendering, including while a replay is paused.
            animator.runtimeAnimatorController = null;
            animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
            graph = PlayableGraph.Create("Hindsight player");
            graph.SetTimeUpdateMode(DirectorUpdateMode.Manual);
            mixer = AnimationMixerPlayable.Create(graph, Names.Length);
            var output = AnimationPlayableOutput.Create(graph, "Player pose", animator);
            output.SetSourcePlayable(mixer);
            foreach (var clip in clips)
            {
                if (clip == null) continue;
                int i = System.Array.IndexOf(Names, clip.name);
                if (i < 0 || takes[i].IsValid()) continue;
                takes[i] = AnimationClipPlayable.Create(graph, clip);
                takes[i].SetApplyFootIK(false);
                duration[i] = clip.length;
                graph.Connect(takes[i], 0, mixer, i);
            }
            graph.Play();
        }

        public void Dispose()
        {
            if (graph.IsValid()) graph.Destroy();
        }

        void Mix(Take take, float weight, float phase)
        {
            int i = (int)take;
            if (!takes[i].IsValid()) return;
            mixer.SetInputWeight(i, weight);
            if (weight > 0f) takes[i].SetTime(duration[i] * phase);
        }

        public void Sample(Vector2 velocity, float seconds, float cycles, float topSpeed,
            float fallSeconds, float fallDuration, out float falling)
        {
            float speed = velocity.magnitude;
            float backward = Mathf.SmoothStep(0, 1, Mathf.InverseLerp(.15f, -.35f, velocity.y / Mathf.Max(speed, .1f)));
            float progress = Mathf.Clamp01(fallSeconds / fallDuration);
            falling = duration[(int)Take.Fall] > 0f
                ? Mathf.SmoothStep(0f, 1f, progress / .33f) : 0f;
            float moving = Mathf.InverseLerp(.12f, 1.45f, speed) * (1f - falling);
            float jog = Mathf.InverseLerp(1.45f, 3.15f, speed);
            float sprint = Mathf.InverseLerp(3.15f, topSpeed, speed);
            float forward = moving * (1f - backward);

            // Align the planted left foot across the clips. Jogging.fbx contains
            // three gait cycles in its 77 frames. Every other run contains one.
            Mix(Take.Idle, 1f - falling - moving, Mathf.Repeat(seconds / duration[0], 1f));
            Mix(Take.Walk, forward * (1f - jog), Mathf.Repeat(cycles + .47f, 1f));
            Mix(Take.Jog, forward * (jog - sprint), Mathf.Repeat((cycles + .34f) / 3f, 1f));
            Mix(Take.Sprint, forward * sprint, Mathf.Repeat(cycles + .375f, 1f));
            Mix(Take.Retreat, moving * backward * (1f - jog), Mathf.Repeat(cycles + .5f, 1f));
            Mix(Take.Backpedal, moving * backward * jog, Mathf.Repeat(cycles + .55f, 1f));

            // Fall Flat starts with a long run-up. Enter as balance is lost and
            // align its first impact (frame 31/76) with the recorded tackle.
            float phase = Mathf.Lerp(16f, 31f, progress);
            // The remainder of the source clip has a large, two-legged bounce.
            // Keep the first compression and let the leg targets settle to turf.
            if (fallSeconds > fallDuration)
                phase = Mathf.Lerp(31f, 35f, (fallSeconds - fallDuration) / .24f);
            Mix(Take.Fall, falling, phase / 76f);
            graph.Evaluate(0f);
        }
    }
}
