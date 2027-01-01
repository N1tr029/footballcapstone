# Review film in Hindsight

In **My videos**, choose **+ Add video**. The local file opens for film
review while the service analyzes it. Pause, slow down, step frames, draw or
save a coaching note immediately. You can reopen footage from **My videos**
with **Watch original**, including when an analysis fails.

When the replay is ready, the film keeps its place. Open the replay to compare
the original with the reconstruction in split view. Within the same play,
the switch keeps the current moment and loop. A long recording may contain
several separate reconstructed clips. Choose the one covering the sequence.
The **Game data** and **Sample replays** libraries can show tracking without video.

To inspect a pass, choose **Throw** on the timeline, go back about half a
second and play at **0.25x**. Use **Split view** to compare the movement
with the source. Switch to **3D replay** and open **Cameras & tools** to
see the throw from another angle. **Clips & notes** keeps your observations
with the play.

For a reconstructed throw, the quarterback can move backward while looking
downfield. The release uses a right-handed throw with a left-foot plant.
The app estimates the grip and the point of release from the passer and
pass timing. It does not determine handedness or measure the elbow and
wrist from video. Use the original for technique review.

## Read the footwork

In **3D replay**, use **Behind offense** to watch the pocket form. Slow
to half speed and follow a tackle from his first step into contact. For
coverage, follow a defender from the snap until he turns to run.

The detailed player rig blends walk, run, sprint, lateral shuffle,
backpedal, kick set and power steps. A player can give ground while
facing the rush. An extended block needs a pair of observed opponents
facing each other across several samples. The two players share a contact
time and have different foot and hand actions. A recorded `qb_slide`
event on an observed carrier enables a separate feet-first slide.

Stance, hand placement and leverage are illustrations. The tracking
data does not tell us which foot planted or who won a block. Check the
original film before coaching a player's technique.

## Watch a crossing

In **Behind offense**, follow the center for the first two seconds after
the snap. Switch to **Overhead** to check which players actually crossed.
When two paths come too close, the replay plans a short sidestep and
plants each boot on the adjusted path. During contact it separates the
hips, chest, shoulder pads and helmets, then repositions free forearms.
The original player coordinates and the evidence for possession stay
unchanged. A player's rendered body can therefore sit slightly to the
side of a tracking marker.

An estimated player yields to a measured one. Only measured opponents
can start a block. Hiding estimates can make it easier to compare the
remaining players with the original footage. See the
[tracking and contact checks](contact-replay.md) for measurements and limits.

During a shotgun snap, the replay checks for a continuous series of
interpolated ball positions from the snapper to the quarterback. When
the endpoints agree with the recorded carriers, the ball travels between
them until the exchange completes. This is an estimated flight.

Occasionally a player track jumps to another body just before a long
obstruction. If the source step is too large for a runner and the same
player reappears nearby, the replay can mark that point as estimated and
bridge to the next sighting. The original observations stay in the upload.

## Review the game situation

Look for the down and distance in the top bar. Click it or **Situation** to
review the play. Leave Focus mode first. To save part of a long recording,
mark it with **I** and **O**. Press **T** for a saved rep and choose
**Details → Situation** on its row.

The player checks the broadcast graphic on several frames. It fills in
the down, distance or goal to go, quarter, clock and offense's score margin
when supported. It estimates the spot separately from field markings or the
formation. On an upload still processing, open **Situation** while the
graphic is visible for a local read of the paused play. Reopen the panel
when tracking finishes to see the defensive read.

**Example from the Oregon–Washington State film.** On third and goal from
about the six, the app followed nine defenders through the first second.
Two crossed the line. Check whether the guard and center could help each
other inside, then look for the quick slant or flat against the underneath
defender. A defender crossing the line alone does not establish a blown block.

Choose **Snap** or the time after it, such as **+1.1s**, to inspect the
same defender on film. A mint outline appears only near observed positions.
The times are relative to an estimated snap. The app withholds a movement
read when it cannot establish the field, the sides, the snap or a consistent
path. In that case the call is labeled **Situation only**.

Review any prefilled values against the film. Correct them or use **Use film**
to restore the automatic read before saving. Example entries include
**Own 47**, **50**, **Opp 8**, **Goal** and **-4** for trailing by four.
Leave unknowns blank. **Save situation** keeps the correction with this
clip, loop or rep. New reps keep the read for offline playback. The CSV
includes the situation fields. It does not include the full track or video.

## Work through a longer recording

For a longer recording, choose **View progress** after the field scan. Use the
arrows to pick a play by time. **Track next** moves it ahead of waiting plays
after the current one finishes. **Open replay** works as soon as that play
is ready. **Hide** keeps analysis running. If you stop a multi-play job,
**Resume analysis** can finish the remaining queue. The scan can miss plays
and split a long sequence. If the field markings are unclear, go to **Videos**
and choose **Analyze** on the affected clip to run a deeper local search.

If a camera is too close to locate yard lines, choose **Follow on film**
on its row in **Videos**. The player loops the original source range.
The arrows select a short person track and seek to its first detection.
The box disappears outside that track. **Hide** removes the overlay.
Track numbers are local to a single shot. They do not establish a jersey
number, a team or an identity after a camera cut.

In a replay, **Finish\*** pauses at an estimated tackle. The header marks
the estimate. Compare both views and use **Tracking info** to loop gaps.
A missing observation can leave a player at their last known location.
In **Tracking info**, choose **Hide estimated players** to see only players
with a supported field position at the current time. **Show estimated players**
brings them back. An athlete can be visible in the recording while their feet
are hidden, leaving their field position uncertain. If the camera loses
alignment, the app keeps the replay available and pauses model suggestions.
You can always save a range from the original.

On the Mac, a file that the native video player cannot decode can open with
the bundled FFmpeg decoder. It streams a silent 720p view of the local file.
The upload and analysis keep the original resolution. Variable-rate files
can have a timing offset, so verify key moments against the source.

## Break down a play

1. Press **Space** to play or pause. Left and right step one source frame in
   the original recording and one tracking sample in a reconstructed play.
   After reconstruction use **Snap** when available. A clip that starts in
   motion may have no reliable snap. Its video still starts at the clip boundary.
2. Press **I** at the start of a sequence. Move forward and press **O** at the
   end. The sequence repeats until you press **X** or switch clips. Choose
   **0.25x** or **0.5x** to inspect a release or contact.
3. Press **V** to switch between footage, split view and 3D replay. **F** hides
   the analysis panel and lower tray. Press **F** again to bring them back.
4. The replay opens **Behind offense**. It frames the formation from above
   the backfield, then follows the play downfield. Use the arrows to slide
   across the field or change height. **Swap angle** looks back at the offense
   from the defense. Click **Behind offense** again to reset the camera.
   Click a player in **Sideline** or **Overhead** to see their recent path.
   Click again to clear it. **Labels** displays identities when available.
   **C** cycles through the available angles. **Player POV** and **Follow player**
   let you select a subject. In **Follow player**, use the left and right arrows
   in Camera view to orbit the player, and up and down to adjust the height.
   Zoom in for footwork or a catch. Select **Follow player** again to reset the angle.
5. Choose **Draw** to freeze the frame and mark either side of the screen. Use
   **Undo** or **Clear** to revise. These marks are temporary and clear when you
   change the viewing layout, camera or play.
6. In the original or its tracked clip, click **Add a note at this frame** to pause.
   Type a coaching point and press **Enter** or **Save**. Select the saved
   note to return to its timestamp. You can edit, update or delete it there.
   Notes stay in the app's local FilmNotes folder on this device. They are
   separate from uploaded video and model recommendations.

## Prepare a meeting

Press **I** and **O** on the original or its synchronized replay. Press **T**
or choose **Save rep**. Give the rep a teaching point, such as “Read the safety
before the snap,” then save it. Repeat on the same film or another upload.

Open **Videos → Teaching playlist** or press **T**. Use the arrows to reorder
reps. Choose **Loop** for one rep or **Play all** to run the reel in order and
pause at the end. The reel remembers playback speed and original video times.

The first save copies the full recording locally. Ranges from the same upload
share one copy. Keep enough disk space for the recording. The playlist can play
the original footage offline on this device. The 3D reconstruction and model
reviews need the local tracking service. Removing a rep retains its cached
video for undo. A meeting export includes full recordings and staff notes.
See the [meeting guide](meeting-review.md) for filters, prompts, drawing layers,
second-camera sync, CSV exchange and offline recovery.

## Correct a player through traffic

In the original tracked play, open **Tracking info**. Use **Next gap** and
**Previous gap** to review interruptions after a player's first observation.
Each entry shows the player, time range and number of measured samples in
the proposed loop. The count describes observation support. It cannot tell
you whether the player went off camera, was hidden, or changed identity.
**Loop this gap** opens the comparison with player labels. If you already
have a loop, save it first or choose **Replace loop with gap**.

1. Pause in **Sideline** or **Overhead** on the first frame showing two
   teammates assigned to the wrong paths. Check the original in split view.
2. Click the first player in 3D, choose **Swap tracks**, select the second
   teammate, and choose **Confirm swap**. Both positions must be observed on
   that sample. The swap changes their paths and possession from here forward.
3. Scrub backward through the crossing. Use the undo control on the player
   card to reverse the most recent local change.

The app keeps a local edit history keyed to the video and play. Reanalysis
checks source times and observed trajectories before reapplying edits. An
uncertain match holds that edit and any later ones for review. Choose **Review
edit** on the original tracked play to pause at its timestamp. Check the source
and step to a nearby observed frame if needed. Select the player or pair, then
**Relink** or **Skip edit** and confirm. Click a player to undo a review.
A separate upload has its own history. The source
track, downloaded tracking data and model predictions stay unchanged.

## Reading the reconstruction

The original footage shows what the camera captured. The replay estimates
body poses, ball height and contact from tracking. **Tracking info** shows how
many players had tracking support, gaps at pass events when available, and the
number of frames with a ball position for analysis. Ball positions include
estimates. **Tackle inferred** flags a reconstructed finish without a recorded
tackle event. A tilde on a label marks an estimated position. Gaps in the
player trail indicate missing observations. **Show suggested play** and
**Explore other what-ifs** display separate illustrations. Original footage
remains the reference when you compare an alternative. Some clips lack enough
evidence for a suggestion.

The synchronized preview is silent. Its frame accuracy depends on source
timestamps, the detected snap and the platform video decoder.

## Match a player to the film

The app estimates jersey, pants, helmet and trim colors from several players
across early frames of an uploaded play. Team A and Team B identify the two
groups. Yellow and blue are fallbacks when the video lacks enough clear,
distinct samples. The Varsity models share a rig with variations in pad width.
Cuts, foot plants, catches and tackle poses are reconstructed from the tracks.
Check the original film for precise foot contact, hand placement and technique.
Unidentified players have blank jerseys until a number is available.

Pause at a clear number. In **Sideline** or **Overhead**, click the player
in the original reconstruction, enter a number from 0 to 99, and choose
**Set jersey**. **Reset** restores the original label. A coach label applies
to the whole track on this device. Check the player before and after traffic,
especially after reprocessing the same clip. The tracker can switch people.
The label leaves the automatic count and model inputs intact.

See [measured tracking coverage and timing](tracking-evidence.md) and
[coaching workflows](coaching-workflows.md) for examples.
