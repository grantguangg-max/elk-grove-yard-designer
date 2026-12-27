# YardViz v18: keep or replace plants, two routes, marking tips

Includes everything since v16 (v16.1 garage fix, v17 area marking, v17.1 larger requests),
so this one zip brings your repo up to date whatever you deployed last.

## What's new on the design page
1. Your yard photo
2. Keep or replace? Each plant we find is outlined and numbered; Keep (default) or Replace.
3. What should change? "Let YardViz decide" (nothing to mark) or "I'll choose the area" (default):
   the paint tool, with a "How to mark the area" panel the first time ("Don't show this again"
   is remembered in that browser; "How to mark" reopens it).
4-6. About this yard, style and budget, quick picks (as before).

Kept plants are pasted back from your photo on both routes. Replaced plants are removed whole.

## Optional: see the plants Gemini finds (no deploy needed)
    cd ~/projects/elk-grove-yard-designer
    unzip -o /mnt/c/Users/casse/Downloads/yardviz-plants-v18.zip
    python3 scripts/try_auto_area.py web/examples/before.jpg --timeout 60
    cp ~/before-area.jpg /mnt/c/Users/casse/Downloads/

## Deploy
    cd ~/projects/elk-grove-yard-designer
    unzip -o /mnt/c/Users/casse/Downloads/yardviz-plants-v18.zip \
      && grep -c keep_original services/app/worker.py \
      && python3 -m pytest -q \
      && cd infra && cdk deploy YardSiteStack

Expect a count of 1 or more and "154 passed".

## Check after deploy (private window, yardviz.com > Try the sample yard)
- Step 2 lists 4 plants. Set "Large shrub in front of the porch" to Replace.
- Step 3: the tips panel opens; tick "Don't show this again", Got it. The shrub has a yellow outline.
- Make the design: the porch shrub is gone (wall and window drawn behind it); the street trees are unchanged.
- Try again with "Let YardViz decide": no paint tool; the design still keeps the plants you kept.

## Commit
    cd ~/projects/elk-grove-yard-designer
    git add -A && git commit -m "v18: keep or replace plants, two routes, marking tips (includes v16.1-v17.1)"
    git tag v0.6-plants && git push && git push --tags
