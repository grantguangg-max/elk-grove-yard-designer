# YardViz v16.1: keep garages (open or closed) out of the design

## Deploy
    cd ~/projects/elk-grove-yard-designer
    unzip -o /mnt/c/Users/casse/Downloads/yardviz-garage-fix-v16.1.zip \
      && grep -c garage_preserved services/app/worker.py \
      && python3 -m pytest -q \
      && cd infra && cdk deploy YardSiteStack

Expect a count of 5 or more, then 137 passed. Only Lambda code changes.

## Check the reviewer on the bad design (read-only)
    cd ~/projects/elk-grove-yard-designer
    python3 scripts/review_design.py ef53183bf95843528d3cc96350903807

It should now print "garage_preserved": false and "Passes: False".
