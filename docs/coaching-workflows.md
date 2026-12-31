# Hindsight in a football staff room

**Product research and pilot plan · December 13, 2026**

Start with one meeting. A coach brings a clip, freezes the moment of decision, asks what the player saw, then uses a second angle to explain the spacing. The player names one adjustment for the next practice rep. That is a concrete test of whether 3D adds anything to film study.

This is desk research informed by published accounts from football staffs and a hands-on audit of two local uploads. Some accounts were published by a vendor. They describe particular programs and provide leads for interviews. We have no evidence yet that a staff will pay for Hindsight or that the new replay improves decisions on the field.

## What would earn a place in the week

| Staff member | Job and deadline | What Hindsight should make easy | Where the evidence runs out |
|---|---|---|---|
| Head coach handling video at a small program | Pull three teachable reps before Saturday review | Start with a local file, mark a moment, write one cue, recover it after closing the laptop | Coaches in this role may have no one available to fix tracking |
| Video coordinator or student assistant | Get both angles, play numbers and tags ready for staff | Import the existing breakdown, preserve play order and flag clips that need attention | A successful upload says little about whether assignments are visible |
| Offensive coordinator and QB coach | Decide which coverage or pressure recognition to rehearse | Freeze before release, show only defenders with tracking support and compare the actual throw with one alternative | A route finishing open does not establish that the throw was available on time |
| Defensive coordinator and position coach | Check leverage, pursuit and fits against the coming opponent | Compare the wide and end-zone views, trace one defender, record the coaching point | Body angle, gaze, contact technique and responsibility require film and the call |
| Player | Understand one responsibility before the next period | Watch a short rep, commit to a read before the reveal, compare it with the coach's cue | A watched clip is weak evidence of learning. Check the next unfamiliar rep |

### A plausible workflow for one game week

**Saturday morning, review our game.** At [Jenks High School](https://www.hudl.com/blog/dominating-with-data-jenks-high-school-knows-its-numbers), staff described finishing the prior game with players before turning to opponent breakdown that afternoon. Give the position coach a fast way to select a positive rep, a correction, and a comparable rep. On each, save a timestamp, an observable cue and the expected response. Preserve source order so the staff can inspect what happened on the previous snap.

**Saturday afternoon and Sunday, build the opponent plan.** Jenks staff described entering roughly 30 fields and using Sunday to review tendencies. [Terry Joseph’s account of college defensive preparation](https://coachandcoordinator.com/insight-into-the-work-of-a-defensive-passing-game-coordinator/) includes grouping RPOs by formation and studying tempo by game. Start by importing the staff's spreadsheet, keep its terminology, and make each count open the exact clips behind it. Separate hurry-up, goal-line, red-zone and reserve series before generalizing about third down, as [Coach Vass describes](https://www.hudl.com/blog/coach-vass-essential-scouting-checklist). Always show numerator and denominator. Four of five plays in one game warrants a film check.

**Monday, teach one read.** [La Jolla head coach Tyler Roach](https://www.hudl.com/blog/blitz-extended-coverage-a-week-of-game-planning-with-coach-tyler-roach) describes sharing small groups of clips during the week and framing individual study as five to ten minutes. A useful lesson could show two examples of the same look, stop the third at the snap, and ask the player to identify the conflict defender. Save the response before revealing a coach's explanation. The player view in Hindsight approximates a viewpoint. Eye direction and what a player actually perceived remain unknown.

**Tuesday and Wednesday, turn film into reps.** [Southwest Florida Christian Academy’s practice example](https://www.hudl.com/blog/using-data-to-help-with-practice-flow) connects opponent frequency with the allocation of inside-run and team periods. In a hypothetical 12-rep period, a concept appearing on 6 of 24 comparable snaps starts with three scout-team reps. The coordinator can increase that number for a difficult fit or a recent error. Attach the example and coaching cue to the practice line, then pair the practice clip with the original.

**Thursday, close the loop.** [A USA Football coaching account](https://blogs.usafootball.com/blog/1605/enhance-player-understanding-with-flipped-coaching) describes short narrated reviews that pair positive and corrective examples from practice. Ask players to explain a cue on fresh film. Check the staff's next practice grade for the same situation. In the offseason, group those corrections by position and scheme for the type of [staff evaluation described by USA Football](https://blogs.usafootball.com/blog/1585/offseason-evaluations-should-include-players-schemes-and-coaching-staff).

## Three sessions to try in the current desktop build

### 1. Quarterback room · What could the passer see at release?

Open the 9.7-second SF/SEA upload in **Split view**. Choose **Snap** and press **I**. Choose **Throw**, then **Arrival** and press **O**. Replay at half speed. Pause before the throw and ask the quarterback to point to the read on the film. Use **Overhead** to inspect spacing, then return to the sideline. Click the receiver to inspect the observed part of the path. Check **Tracking info** before discussing any suggestion.

This sample loses 9 of 22 players at the automatic release and 15 at arrival. The automatic release is about 0.17 seconds early against a manual reference. Verify the release on film. Never infer an empty throwing lane from an off-screen defender. Save a note such as “Which defender changes the read as the back releases?” The answer depends on the actual play call.

### 2. Position meeting · Where did the pursuit angle change?

On the same clip, clear the first loop with **X**. Loop from arrival through the finish. Check the wide angle, trace the pursuing defender, and use **Draw** to indicate the leverage the coach wanted. Compare with the original at quarter speed. If a number is legible, click the track and choose **Set jersey**. Check the track on both sides of traffic before attaching a name or grade.

The receiver stops near another track. Hindsight illustrates the finish and marks it **Tackle inferred**. The paths support a discussion of convergence. The animation cannot establish the tackler of record, precise hand placement, body mechanics or responsibility. Grade from the footage. A useful note asks for the next landmark the defender should aim for.

### 3. Film assistant · Can we teach from a weak track?

Open the 6.2-second Oregon / WSU upload. Compare the formation with the original. The automatic reconstruction retains 19 tracks, with 71.1% of possible track samples supported and zero accepted airborne ball sightings. Show the coach what can be seen before the snap, switch to **Footage** for the action, and mark the missing angle in a note. Do not manufacture a quarterback grade. If the missing angle is essential, request that specific shot from the video coordinator.

[Viewer controls and local saving](film-review.md) · [Measurement methods and limitations](tracking-evidence.md)

## What to build next, in order

These are product recommendations. The times below are proposed pilot targets. The [tracking audit](tracking-evidence.md) reports the measurements.

| Priority | Deliverable | Reason and acceptance check |
|---|---|---|
| 1 | Open the native video before analysis. Allow notes, in/out points and tags while tracking runs or fails. | The historical cold job took 23 minutes for 6.2 seconds of film. The desktop currently needs a tracked clip for synchronized review. Target a first usable frame within five seconds on supported local files. Preserve notes across retries. |
| 2 | Cutups that preserve play IDs, with a small CSV import/export and two-angle sync | Let an assistant bring an existing breakdown. Start with game, play, quarter, down, distance, field zone, personnel, formation, motion, call, result and optional unit tags. Test 50 plays including duplicate numbers, unknown columns and a missing angle. Every row must retain its original ID and notes. |
| 3 | Review exceptions before putting a player in front of the room | Give the operator a queue of missing or switched tracks, a way to split or relink one, and a film-only fallback. Let coaches hide estimated players. Keep original data and edits recoverable. Every correction should be traceable to an operator and source frame. |
| 4 | Reduce tracking time where measurement shows the cost | Time calibration, propagation, reverse recovery, ball inference and rendering independently. Compare a fast preview with a fully checked pass on the same clips. Pilot target for an isolated ten-second play is a useful spacing preview within 60 seconds. Publish error and missingness alongside speed. |
| 5 | Small teaching playlists and an answer-before-reveal mode | Save three to five moments, a prompt and one response per athlete. First validate with an in-person meeting. Add private distribution only after agreeing on access, retention, deletion and export with the program. |
| 6 | Improve the close-up rig and tackling library | Capture original paired contact performances, cuts, backpedals and blocks from multiple directions. Evaluate foot slip, body intersections, changes of direction and timing against held-out film. Preserve the path, event evidence and repeatability under reverse seeking. |

The visual bar should depend on the coaching task. A quarterback needs readable windows, coverage and timing. A running backs coach needs a stable cut point relative to the block. A technique coach needs the actual camera frame. Keep full-speed and slow-motion film one action away. Hide a recommendation when the relevant defenders have no supporting observations.

## A pilot that can change the recommendation

Recruit one small high school staff with shared duties and one college staff with a dedicated video role. Include a coordinator, a position coach and the person who handles uploads at each. Use footage the program approves for the session. Published accounts above are secondary evidence for the design. These sessions would produce direct evidence.

1. **Observe the existing workflow.** Ask the operator to show last week's breakdown from receipt through the first position meeting. Record the handoffs, time spent retagging, tools used, overnight jobs, failed imports and who fixes each failure.
2. **Run a crossover exercise.** Have each coach prepare comparable sets of five unseen reps in the current tool and in Hindsight. Alternate which tool comes first. Keep the same tasks, time budget and source angles. Time the work and count interruptions. Ask which moment benefited from the 3D view and what they would omit.
3. **Test the most dangerous error.** Include one occluded defender and a pass where the field view cuts away. Pause before the reveal. Ask which people were visible, where a projection began and whether the coach would grade the rep. Record any false confidence and its cause.
4. **Check teaching transfer.** Ask the position group to identify a read or landmark on a new rep. Grade with the coach's rubric. Compare with equivalent film-only teaching and revisit the cue at the next practice.
5. **Test adoption.** Leave the tool available for the next two game weeks without scheduling a required demo. Check whether staff return voluntarily, what they export, and which task still sends them back to another tool.

| Pilot decision | Proposed threshold to discuss with staff |
|---|---|
| Protect prep time | Median preparation time for five teaching moments at least 25% shorter, with no lost tags, clips or notes |
| Protect trust | Every test participant can distinguish original footage, missing tracks, a reconstructed tackle and a simulated alternative. Any mistaken player grade triggers a review. |
| Prove value of 3D | Coaches can point to a specific decision clarified by the second angle, and players improve or maintain performance on unseen examples |
| Test operational fit | The program can reopen its session offline, recover from an interrupted job and export its own work without an engineer |

### Score the timed exercise locally

Copy the [blank pilot sheet](calibration/meeting-pilot.csv) to a private folder.
Use a coach code and a unique rep code for each teaching moment. Alternate
which tool comes first across coaches. Time each moment from opening the film
to saving the teaching point. Include interruptions in the elapsed seconds.
Enter `yes` or `no` for unseen footage in both tools. For Hindsight, interrupt
analysis, reopen offline and verify each clip, its tags and its notes before
filling the remaining columns. Keep the video and staff names out of the CSV.

Run `.venv/bin/python -m scripts.score_meeting_pilot /path/to/pilot.csv` from
the project root. The scorer compares the two medians for each coach. A pass
requires five unseen moments per tool, at least 25% less preparation time,
no losses and successful offline recovery. Record trust, teaching transfer
and adoption separately.

### Questions worth asking in person

- Show the last time you had to fix a bad tag, player ID or camera angle. How long did it take?
- Which three clips made it into this week's position meeting? What made the other clips less useful?
- Where would a different viewing angle have changed your explanation? Where would it have been misleading?
- What must be ready before the first staff meeting, and which tasks can finish overnight?
- Which clips can leave this device, who can view them, and who owns deletion when a player leaves?
- If you could keep only one feature after the pilot, which would replace work you already do?

### Accuracy study before expanding beyond the pilot

Reserve previously unseen games from different programs. Stratify by sideline, end-zone, broadcast, day, night, camera motion, number size, run/pass, traffic and failed calibration. Start with at least 60 plays across six games for an engineering pilot. Increase the sample before making broad performance claims. Have two reviewers independently mark visible players, points of ground contact, identity through crossings, ball visibility and events. Resolve disagreements and report their size.

Use an independent field reference where possible. Score visible-player recall and false detections, identity switches per player-minute, median and 90th-percentile field error, jersey precision and coverage, event error in source frames, and ball recall only when visible. Include failed plays in the denominator. Report results per game and camera type. Separate observed samples from interpolated ones. Compare release-only feedback with the same staff's film grade before showing any automated grade to players.
