# YardViz v17: mark the area to redesign

Includes v16.1 (the garage fix), so deploy this even if v16.1 didn't go out.

## What changed
- Design page step 2, "Mark what to redesign": paint or erase over the photo, brush size, Undo, and
  "Mark the lawn and beds for me" (Gemini finds the lawn and beds; it runs automatically when the step opens).
- The design only changes the marked area. The worker pastes your original photo back over everything else,
  so the house, garage, driveway and cars can't change.
- Result page: "Show the areas I marked". "Change my choices" brings the marked area back.
- The sample yard comes with its areas already marked.

## 1. Try the automatic marking first (no deploy needed)
The model name for "Mark the lawn and beds for me" is segmentModel in infra/cdk.json (gemini-3.8-flash).
Check it works with your Gemini key on one of your photos:

    cd ~/projects/elk-grove-yard-designer
    unzip -o /mnt/c/Users/casse/Downloads/yardviz-area-v17e.zip
    python3 scripts/try_auto_area.py web/examples/before.jpg

It prints the areas and how long it took, and saves before-area.jpg in your home folder with them shaded green.

## 2. Deploy
    cd ~/projects/elk-grove-yard-designer
    grep -c composite services/app/worker.py \
      && python3 -m pytest -q \
      && cd infra && cdk deploy YardSiteStack

Expect a count of 1 or more and "148 passed". CloudFormation adds the route POST /api/photos/{id}/area,
lets the API read the Gemini key, and lets the site read saved areas from the media bucket (CORS GET).

## 3. Check after deploy (private window)
- yardviz.com > Try the sample yard: step 2 shows the beds and curb strip in green. Paint, erase, Undo.
- Continue, pick a style, make the design. The house, garage and driveway match the photo exactly.
- On the result, tick "Show the areas I marked".
- With your own photo: step 2 marks the lawn and beds by itself within a few seconds.

## Commit
    cd ~/projects/elk-grove-yard-designer
    git add -A && git commit -m "v17: mark the area to redesign; garage protection (v16.1)"
    git tag v0.5-area && git push && git push --tags
