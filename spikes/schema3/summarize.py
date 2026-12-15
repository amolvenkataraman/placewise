# ruff: noqa: E501, SIM115  (throwaway spike code)
"""Print the spike's results.json as the tables in docs/pack-format-v3.md."""

import json
import statistics as st
import sys

R = json.load(open(sys.argv[1]))
mb = 1e6
for pack in ["world", "ind", "usa"]:
    print(f"\n{pack}: tar.xz {R[pack]['xz_archive'] / mb:.1f} MB")
    print(
        "| ordering | layout | file MB | head KB | lookup req | lookup KB | prefetch KB | after prefetch req / KB / rounds | region req | region KB |"
    )
    for order in ["orig", "hilbert"]:
        r = R[pack][order]
        print(f"| {order} | raw (inflated) | {r['raw']['size'] / mb:.1f} | | | | | | | |")
        print(f"| {order} | whole file zstd -19 --long | {r['raw']['zstd19_long'] / mb:.1f} | | | | | | | |")
        for k, v in r.items():
            if k in ("raw", "sections"):
                continue
            L, G, P = v["lookups"].values(), v["regions"].values(), v["lookups_prefetched"].values()
            print(
                f"| {order} | {k} | {v['size'] / mb:.1f} | {v['head']['dir_bytes'] / 1e3:.0f} | "
                f"{st.mean(x['requests'] for x in L):.0f} | {st.mean(x['bytes'] for x in L) / 1e3:.0f} | "
                f"{st.mean(x['prefetch_bytes'] for x in P) / 1e3:.0f} | "
                f"{st.mean(x['requests'] for x in P):.0f} / {st.mean(x['bytes'] for x in P) / 1e3:.0f} / "
                f"{max(x['rounds'] for x in P)} | "
                f"{st.mean(x['requests'] for x in G):.0f} | {st.mean(x['bytes'] for x in G) / 1e3:.0f} |"
            )
print("\nhttp", json.dumps(R["http"]))
print("schema2 open ms", R["schema2_open_ms"])
print("agreement", set(map(str, R["agreement"].values())))
