# Manual baseline: how long does matching a picture take by hand?

Written and committed **before** any manual attempt is recorded (Dec 21, 2026). This test is new and comes after the benchmark freeze. It measures user value (time and outcome), not the loop. Every attempt is reported, including attempts that time out or lose to BlendLoop.

## Question

How long does a person take to bring a scene as close to a reference picture as BlendLoop gets in one run (a 60 s loop budget, about 3 to 11 cents)?

## Arm A: the voxel puzzles in the browser (anyone, no Blender needed)

- Open https://rmonsur.github.io/blendloop/play/ and choose **Mode: Time study**.
- Do puzzles variant_01 to variant_05 in order. Do not watch BlendLoop's recorded run on a puzzle before attempting it.
- The clock starts on your first move. Press **I'm done** when you think your scene matches the picture. There's no cap.
- Press **Copy result** and paste the line into `results.jsonl`. Each line holds the elapsed time, the number of moves, the 3D error ratio (hidden goal, lower is better), and BlendLoop's recorded ratio on the same puzzle.
- **Bias, stated up front:** dragging on a ground plane is easier than moving objects in Blender's UI, so this arm makes a person faster than they would be in Blender. That favours the human.

## Arm B: the guard tower in Blender (the builder, Blender 5.3)

- Build the start scene: `blender -b --python demo/showcase/build_scene.py -- --blend ~/tower_start.blend`.
- Open it in Blender, start a stopwatch, and move the 6 movable pieces and 3 lights by hand to match `demo/showcase/reference.png`.
- Check progress at any time: save, then run `blender -b ~/tower_start.blend --python demo/showcase/score_manual.py`. It uses the loop's own render and verifier with zero model calls. Checking time counts toward the total.
- Stop when V ≤ 1.0604 (BlendLoop run 2's final V), or at 15 minutes. Log the attempt with `--elapsed-s <seconds>`.
- **Bias, stated up front:** the builder designed this scene and knows which pieces are off. That favours the human.

## What gets reported (decided now)

- For each arm: n attempts, the median human time, and how many attempts got as close as BlendLoop or closer (Arm A: ratio ≤ BlendLoop's ratio; Arm B: V ≤ 1.0604).
- **Time saved** = median human time − 60 s (the loop budget), reported with n and the biases above. If the median human time is under 60 s, the report says BlendLoop saved no time.
- Participants are labelled ("builder", "volunteer-1"). No names or contact details are stored.
- `bench/manual_baseline/summarize.py` produces the numbers from `results.jsonl`.
