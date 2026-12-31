# Run a film meeting in Hindsight

Start with the [original recording](film-review.md). You can prepare a meeting while analysis runs. Saved footage plays offline, even if reconstruction fails.

## Build the cut-up

1. Press **Space** to pause. Use the arrow keys to step. Press **I** on the first frame and **O** on the last. Both frames are included.
2. Set the playback speed. Press **T**, name the rep and choose **Save rep**. Wait for the offline save to finish. Repeat for each teaching point.
3. Open **Videos → Teaching playlist** or press **T**. Choose **Details** to label each rep. Enter the same **Game ID** for recordings from the same game.
4. Filter with terms such as `down=3 distance=4 group=DB concept=mesh`. All terms must match. You can also search formation, player, result and tags. Clear the filter before reordering with **↑** and **↓**.
5. Choose **Loop** for one rep or **Play all** for the filtered sequence. **Prev** and **Next** move between matching reps.

The desktop player can save reps from VP9 broadcasts using its bundled
decoder. When changing angles, wait for the new picture to settle before
checking alignment. The second file must cover the selected range after
both timing offsets are applied.

## Teach the read

In **Details → Teaching notes**, enter a question and staff answer, then **Save details**. Turn on **Ask first** before starting the sequence. Playback pauses at each question. Enter a response to enable **Reveal staff answer**, then choose **Continue**. **Prompt** reopens the question. Each rep keeps the latest submitted response.

Add a staff responsibility and rubric to enable the grade field. Use **Coach notes** for the rep or **Add a note at this frame** for a timestamp.

For a drawing, loop the saved rep, pause camera A and use **Draw**. Open **T → Details → Angles & ink → Pin drawing**. Pinning again at that frame replaces its layer. Use **Next layer** and **Show drawing** to revisit it.

## Align a second camera

Choose **Details → Angles & ink → Choose video**. Enter camera B time minus camera A time in seconds. If the snap appears at 14.2 seconds on B and 12.0 on A, enter `2.2` for both offsets. Check an event near each end. Adjust the out offset for drift. Both endpoints must fit the second recording. **Save alignment**, play the rep and switch with **Angle B** or **Angle A**. Alignment is manual and applies to this rep.

The switch uses the frame currently visible on screen. Pause on A, switch
to B and switch straight back to return to that original frame. Stepping on
B changes the return time. When a decoder is still seeking, the angle button
waits for the picture to settle. The app keeps at most one inactive local
decoder for the other angle and releases it when you leave the rep.

## Exchange a breakdown

Use **Files → Export CSV** for an ordered spreadsheet with stable IDs. For import, **Choose CSV → Map columns**. Type matching column headers, leave unused fields blank and check **More fields** before importing. Match existing reps by play ID. To add ranges, first save a rep from that recording, then supply its recording ID or unique filename and zero-based in/out frames. Imported rows come first. CSV omits video and drawing layers.

## Back up and recover

Choose **Files → Choose folder → Export meeting**. Keep the entire dated folder together and private. It includes full recordings, staff answers, grades, responses, notes and linked edits. Allow disk space for video copies. Removing a rep retains its cached footage for undo.

To recover, select the dated folder containing `meeting.json` and confirm **Restore folder** twice. Verification happens before the list is replaced. **Undo** reverses playlist changes. Merged timestamp notes and player edits remain separate. An interrupted save can reopen from the last intact index. Restore a verified backup if footage is missing.

Before the meeting, quit and reopen Hindsight offline. Play each rep and check both angles. Reviewing a 3D correction still requires the corresponding tracked replay.
