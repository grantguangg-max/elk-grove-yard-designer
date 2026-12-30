# 0068: Real photos of the plants

Grant, on the planting map's plant list: "Can we make the plant images look more closer than the real one? The current version look like a different
picture style." The drawings came from a few shapes and colors, so a redbud tree looked like a shrub with daisies.

## Decision

- The shopping list and the map's lists show a real photo of each plant. The map itself stays a drawing, because it has to be read as a plan.
- The photos come from iNaturalist's open data and are free for commercial use: CC0, or CC BY with credit. Photos marked "non-commercial" are left out.
  `scripts/plant_photos.json` keeps the photo, its license and who took it; `photo-credits.html` shows them all. Each photo was picked by eye.
- We keep our own small copies (600 by 360 pixels, about 50 KB each) in `web/plants/`. A page loads only the plants on its list. No call to another site, no model
  call and no cost for a plan.
- Ground, stone, boulders, lights and walls in the map's list are cut from our own designs.
- The API adds the plant's id from our list (`look.id`). A plant without a photo, or a photo that doesn't load, gets the drawing from before.
- A line under the list says that the photo can show a close relative. Many garden varieties have no free photo, so theirs shows the species or its nearest kin.

## Limits

- 225 of the 229 plants we suggest have a photo. Blue oat grass, Iceberg rose, Kent Beauty oregano and pine muhly don't.
- Commonly kept plants that we don't suggest buying, and lawns, have no photo.
- The identification is iNaturalist's, checked by its volunteers, not by us.
- Photos show plants in nature, often in bloom. A plant from a 1-gallon pot looks smaller and plainer.
- To change one: put another photo number in `scripts/plant_photos.json`, delete the old file and run `scripts/make_plant_photos.py`.
