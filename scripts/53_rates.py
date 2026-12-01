"""PLAN addendum (w): playing quality of one model, for the W1 and W2 gates. On the confirmation split (val, first n_games games of
configs/circuit.yaml): the greedy legal move's block rate on must-block positions (>= 4 stones) by threat orientation (the sets of
scripts/40_vertical_map.py), and teacher-best agreement on the control set. Model: $C4N_MODEL (default: the main web export);
writes rates.json to $C4N_RESULTS (default results/). Light forward passes; run on the GPU host with the other (w) stages."""
import importlib.util
import json
import time

import torch

from c4n import config, ns, provenance
from c4n import tactics as T


def main():
    spec = importlib.util.spec_from_file_location("vm", config.ROOT / "scripts" / "40_vertical_map.py")
    vm = importlib.util.module_from_spec(spec); spec.loader.exec_module(vm)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    t0 = time.time()
    model = ns.load_model(dev)
    mv, sc, ln = ns.load_games("val", vm.K["n_games"])
    sets = vm.block_sets(mv, ln)
    ctrl = T.control_set(mv, ln, sc, vm.K["control_n"], vm.SEED)
    with torch.no_grad():
        r = {o: T.rate(model, mv, s, dev) for o, s in sets.items()}
        r["control"] = T.rate(model, mv, ctrl, dev)
    out = {"model": model.cfg, "rates": r, "n_positions": {o: int(len(s["idx"])) for o, s in sets.items()} | {"control": int(len(ctrl["idx"]))},
           "seconds": round(time.time() - t0, 1)}
    path = config.results_dir(vm.CFG) / "rates.json"
    path.write_text(json.dumps(out, indent=1))
    provenance.write(path, vm.K)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
