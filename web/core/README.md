# placewise

Offline geocoding in the browser and Node: name the place at a point, what holds all over an area,
and find places by name. The [placewise](https://github.com/amolvenkataraman/placewise) engine,
compiled to WebAssembly. Your users' coordinates never leave the page.

```sh
npm install placewise
```

```ts
import { fileRangeReader, openPacks } from "placewise";

// a pack you host: only the parts a lookup needs are fetched, with HTTP Range requests
const url = "https://example.org/packs/world-2026.12.pw";
const pwSize = 37_545_600; // size_bytes in the release's index-v3.json
const engine = await openPacks([{ pwSize, readPw: fileRangeReader(url) }]);

const here = await engine.lookup(43.6426, -79.3871, { languages: ["en"] });
console.log(here.label); // "Toronto, Ontario, Canada"

const [paris] = await engine.find("Paris, TX", { limit: 5 });
console.log(paris.place.name, paris.point);
```

- **Data** comes in packs, published at
  [placewise-data](https://github.com/amolvenkataraman/placewise-data/releases). Host the ones you
  need yourself. `world` covers every country; [the
  others](https://github.com/amolvenkataraman/placewise/blob/master/docs/data.md#which-packs-there-are)
  add counties, postcodes, parks and water.
- **Run it in a Worker.** Range reads are synchronous and would block the page.
- **In Node**, call `init` with the module's bytes first
  ([example](https://github.com/amolvenkataraman/placewise/blob/master/docs/wasm.md#use)).
- **Show the credits** of the data you use:
  [ATTRIBUTION.md](https://github.com/amolvenkataraman/placewise/blob/master/ATTRIBUTION.md).

Documentation: [the npm
package](https://github.com/amolvenkataraman/placewise/blob/master/docs/wasm.md), [contested places
and worldviews](https://github.com/amolvenkataraman/placewise/blob/master/docs/worldviews.md),
[search](https://github.com/amolvenkataraman/placewise/blob/master/docs/search.md).

Licensed under Apache-2.0 or MIT, at your option. The data has its own licences.
