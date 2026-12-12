#!/usr/bin/env python3
"""
Calculo de metricas DORA a partir del historial de GitHub Actions, Pull Requests y git.

TP5 - Ingenieria y Calidad del Software (UTN FRT) - Eje 3.

Metricas:
  * Deployment Frequency (DF): despliegues exitosos a produccion / semanas del periodo.
  * Change Lead Time (CLT): mediana del tiempo entre el primer commit de cada PR
    y el despliegue exitoso a produccion que lo incluye.
  * Time to Restore Service (MTTR): tiempo entre que el pipeline queda en rojo en
    una rama de integracion (development / main) y la siguiente ejecucion en verde.
  * Change Failure Rate (CFR, complementaria): despliegues a produccion fallidos /
    intentos de despliegue a produccion.

Uso:
  # Descarga datos de la API de GitHub (opcional: export GITHUB_TOKEN=... para mas cuota)
  python3 scripts/dora/dora_metrics.py --fetch --data-dir scripts/dora/data

  # Calcula usando los datos guardados (no usa la red)
  python3 scripts/dora/dora_metrics.py --data-dir scripts/dora/data --until 2026-12-12T16:30:00Z

Solo usa la biblioteca estandar de Python 3.8+ y el comando `git` del repo local.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = "eltucuu2/tienda-online-tpi"
API = f"https://api.github.com/repos/{REPO}"
CICD_WORKFLOW = ".github/workflows/deploy.yml"
PROD_BRANCH = "main"
INTEGRATION_BRANCHES = ("development", "main")
DEPLOY_JOB = "deploy"
# PRs de sincronizacion o de release: no son "cambios" propios, solo mueven commits.
SYNC_HEADS = ("main", "development")


# --------------------------------------------------------------------------- utils
def parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def fmt_td(hours: float) -> str:
    if hours < 1:
        return f"{hours * 60:.0f} min"
    if hours < 48:
        return f"{hours:.1f} h"
    return f"{hours / 24:.1f} dias"


def http_json(url: str):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def git(*args: str, cwd: Path) -> str:
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


# --------------------------------------------------------------------------- datos
def fetch(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    runs, page = [], 1
    while True:
        chunk = http_json(f"{API}/actions/runs?per_page=100&page={page}")["workflow_runs"]
        runs += chunk
        if len(chunk) < 100:
            break
        page += 1
    pulls = http_json(f"{API}/pulls?state=all&per_page=100")
    jobs = {}
    for r in runs:
        if r["path"] == CICD_WORKFLOW and r["event"] == "push" and r["head_branch"] == PROD_BRANCH:
            jobs[str(r["id"])] = http_json(f"{API}/actions/runs/{r['id']}/jobs")["jobs"]
    (data_dir / "runs.json").write_text(json.dumps(runs, indent=1), encoding="utf-8")
    (data_dir / "pulls.json").write_text(json.dumps(pulls, indent=1), encoding="utf-8")
    (data_dir / "jobs_main.json").write_text(json.dumps(jobs, indent=1), encoding="utf-8")
    print(f"Guardados {len(runs)} runs, {len(pulls)} PRs, jobs de {len(jobs)} runs en {data_dir}")


def load(data_dir: Path):
    runs = json.loads((data_dir / "runs.json").read_text(encoding="utf-8"))
    pulls = json.loads((data_dir / "pulls.json").read_text(encoding="utf-8"))
    jobs = json.loads((data_dir / "jobs_main.json").read_text(encoding="utf-8"))
    return runs, pulls, jobs


# --------------------------------------------------------------------------- metricas
def deployments(runs, jobs):
    """Intentos de despliegue a produccion: runs del pipeline en push a main con job deploy ejecutado."""
    out = []
    for r in sorted(runs, key=lambda r: r["created_at"]):
        if not (r["path"] == CICD_WORKFLOW and r["event"] == "push" and r["head_branch"] == PROD_BRANCH):
            continue
        job = next((j for j in jobs.get(str(r["id"]), []) if j["name"] == DEPLOY_JOB), None)
        if job is None or job["conclusion"] in (None, "skipped"):
            continue
        out.append({
            "run_id": r["id"],
            "sha": r["head_sha"],
            "started": parse_ts(r["created_at"]),
            "finished": parse_ts(job["completed_at"]),
            "ok": job["conclusion"] == "success",
            "failed_step": next((s["name"] for s in job["steps"] if s["conclusion"] == "failure"), None),
        })
    return out


def pr_first_commit(pr, repo: Path, seen: set):
    """Fecha del primer commit propio del PR.

    Toma los commits alcanzables desde la rama del PR y no desde su base, descartando
    los que ya pertenecian a un PR anterior (p. ej. cuando una rama se crea desde otra
    rama de feature todavia no integrada en la base).
    """
    merge = pr.get("merge_commit_sha")
    if not merge or not pr.get("merged_at"):
        return None
    try:
        parents = git("rev-list", "--parents", "-n", "1", merge, cwd=repo).split()[1:]
        if len(parents) == 2:
            rng = f"{parents[0]}..{parents[1]}"
        else:  # squash / rebase merge
            rng = f"{merge}~1..{merge}"
        lines = git("log", "--no-merges", "--format=%H %aI", rng, cwd=repo).splitlines()
    except subprocess.CalledProcessError:
        return None
    own = [line.split() for line in lines if line.split()[0] not in seen]
    seen.update(line.split()[0] for line in lines)
    return min(parse_ts(d) for _, d in own) if own else None


def is_ancestor(a: str, b: str, repo: Path) -> bool:
    return subprocess.call(["git", "merge-base", "--is-ancestor", a, b], cwd=repo) == 0


def change_lead_time(pulls, deploys, repo: Path, until: datetime):
    ok = [d for d in deploys if d["ok"]]
    rows, pending, seen = [], [], set()
    merged = [p for p in pulls if p.get("merged_at")]
    for pr in sorted(merged, key=lambda p: p["merged_at"]):
        if pr["head"]["ref"] in SYNC_HEADS:
            # los PRs de sincronizacion/release no son cambios propios, pero sus commits ya no son "nuevos"
            pr_first_commit(pr, repo, seen)
            continue
        first = pr_first_commit(pr, repo, seen)
        if first is None:
            continue
        dep = next((d for d in ok if is_ancestor(pr["merge_commit_sha"], d["sha"], repo)), None)
        row = {"pr": pr["number"], "rama": pr["head"]["ref"], "primer_commit": first,
               "merge": parse_ts(pr["merged_at"])}
        if dep:
            row["deploy"] = dep["finished"]
            row["horas"] = (dep["finished"] - first).total_seconds() / 3600
            rows.append(row)
        else:
            row["horas_abiertas"] = (until - first).total_seconds() / 3600
            pending.append(row)
    return sorted(rows, key=lambda r: r["pr"]), sorted(pending, key=lambda r: r["pr"])


def restore_episodes(runs, until: datetime, branches=INTEGRATION_BRANCHES, event="push"):
    """Episodios rojo -> verde del pipeline CI/CD por rama."""
    episodes = []
    for br in branches:
        seq = sorted((r for r in runs if r["path"] == CICD_WORKFLOW and r["event"] == event
                      and r["head_branch"] == br and r["conclusion"] in ("success", "failure")),
                     key=lambda r: r["created_at"])
        red = None
        for r in seq:
            if r["conclusion"] == "failure" and red is None:
                red = r
            elif r["conclusion"] == "success" and red is not None:
                start, end = parse_ts(red["updated_at"]), parse_ts(r["created_at"])
                episodes.append({"rama": br, "falla": red["head_sha"][:7], "inicio": start,
                                 "fin": end, "arreglo": r["head_sha"][:7],
                                 "horas": (end - start).total_seconds() / 3600, "abierto": False})
                red = None
        if red is not None:
            start = parse_ts(red["updated_at"])
            episodes.append({"rama": br, "falla": red["head_sha"][:7], "inicio": start, "fin": None,
                             "arreglo": None, "horas": (until - start).total_seconds() / 3600,
                             "abierto": True})
    return sorted(episodes, key=lambda e: e["inicio"])


def pr_branch_episodes(runs, until: datetime):
    """Episodios rojo -> verde en las ramas de trabajo (eventos pull_request) del pipeline actual."""
    branches = sorted({r["head_branch"] for r in runs
                       if r["path"] == CICD_WORKFLOW and r["event"] == "pull_request"
                       and r["head_branch"] not in INTEGRATION_BRANCHES})
    return restore_episodes(runs, until, branches=branches, event="pull_request")


# --------------------------------------------------------------------------- clasificacion
# Rangos del Accelerate State of DevOps Report (2022 para High/Medium/Low; Elite segun 2021).
def classify_df(per_week: float) -> str:
    if per_week >= 7:
        return "Elite (a demanda, varias por dia)"
    if per_week >= 1:
        return "High (entre diaria y semanal)"
    if per_week >= 1 / 4.345:
        return "Medium (entre semanal y mensual)"
    return "Low (menos de una vez por mes)"


def classify_lt(hours: float) -> str:
    if hours < 24:
        return "Elite (< 1 dia)"
    if hours <= 24 * 7:
        return "High (1 dia - 1 semana)"
    if hours <= 24 * 30:
        return "Medium (1 semana - 1 mes)"
    return "Low (1 - 6 meses)"


def classify_mttr(hours: float) -> str:
    if hours < 1:
        return "Elite (< 1 hora)"
    if hours < 24:
        return "High (< 1 dia)"
    if hours <= 24 * 7:
        return "Medium (1 dia - 1 semana)"
    return "Low (1 semana - 1 mes)"


def classify_cfr(pct: float) -> str:
    if pct <= 15:
        return "Elite/High (0-15%)"
    if pct <= 30:
        return "Medium (16-30%)"
    return "Low (> 30%; 46-60% en 2022)"


# --------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=Path(__file__).parent / "data")
    ap.add_argument("--repo", type=Path, default=Path("."), help="ruta del repo git (historial completo)")
    ap.add_argument("--fetch", action="store_true", help="descargar datos desde la API de GitHub")
    ap.add_argument("--since", default="2026-11-10T00:00:00Z",
                    help="inicio del periodo (primer run del pipeline CI/CD actual)")
    ap.add_argument("--until", default=None, help="fin del periodo (por defecto: ahora)")
    ap.add_argument("--json", type=Path, help="guardar el resumen en JSON")
    args = ap.parse_args()

    if args.fetch:
        fetch(args.data_dir)
    runs, pulls, jobs = load(args.data_dir)
    since = parse_ts(args.since)
    until = parse_ts(args.until) if args.until else datetime.now(timezone.utc)
    weeks = (until - since).total_seconds() / (7 * 86400)

    deploys = deployments(runs, jobs)
    ok = [d for d in deploys if d["ok"]]
    df = len(ok) / weeks
    cfr = 100 * (len(deploys) - len(ok)) / len(deploys) if deploys else 0.0
    lt_rows, lt_pending = change_lead_time(pulls, deploys, args.repo, until)
    lt_median = statistics.median(r["horas"] for r in lt_rows) if lt_rows else None
    eps = restore_episodes(runs, until)
    closed = [e for e in eps if not e["abierto"]]
    mttr = statistics.median(e["horas"] for e in closed) if closed else None
    pr_eps = [e for e in pr_branch_episodes(runs, until) if not e["abierto"]]
    pr_mttr = statistics.median(e["horas"] for e in pr_eps) if pr_eps else None

    print(f"Periodo: {since:%Y-%m-%d %H:%M}Z -> {until:%Y-%m-%d %H:%M}Z ({weeks:.2f} semanas)\n")
    print("Intentos de despliegue a produccion (push a main):")
    for d in deploys:
        estado = "OK" if d["ok"] else f"FALLA ({d['failed_step']})"
        print(f"  {d['finished']:%Y-%m-%d %H:%M}Z  {d['sha'][:7]}  run {d['run_id']}  {estado}")
    print(f"\nDeployment Frequency : {len(ok)} / {weeks:.2f} sem = {df:.2f} por semana -> {classify_df(df)}")
    print(f"Change Failure Rate  : {len(deploys) - len(ok)} / {len(deploys)} = {cfr:.0f}% -> {classify_cfr(cfr)}")
    print("\nChange Lead Time (primer commit del PR -> despliegue exitoso):")
    for r in lt_rows:
        print(f"  PR #{r['pr']:<3} {r['rama']:<32} {r['primer_commit']:%Y-%m-%d %H:%M} -> "
              f"{r['deploy']:%Y-%m-%d %H:%M}  {fmt_td(r['horas'])}")
    if lt_median is not None:
        print(f"  Mediana: {fmt_td(lt_median)} -> {classify_lt(lt_median)}")
    print(f"  PRs mergeados aun sin desplegar: {len(lt_pending)}")
    for r in lt_pending:
        print(f"    PR #{r['pr']:<3} {r['rama']:<32} esperando hace {fmt_td(r['horas_abiertas'])}")
    print("\nTime to Restore (ramas development/main, rojo -> verde):")
    for e in eps:
        fin = f"{e['fin']:%Y-%m-%d %H:%M}Z por {e['arreglo']}" if e["fin"] else "SIGUE EN ROJO"
        print(f"  {e['rama']:<12} falla {e['falla']} {e['inicio']:%Y-%m-%d %H:%M}Z -> {fin}  {fmt_td(e['horas'])}")
    if mttr is not None:
        print(f"  Mediana (episodios cerrados): {fmt_td(mttr)} -> {classify_mttr(mttr)}")
    print("\nTime to Restore complementario (ramas de PR):")
    for e in pr_eps:
        print(f"  {e['rama']:<28} {e['falla']} -> {e['arreglo']}  {fmt_td(e['horas'])}")
    if pr_mttr is not None:
        print(f"  Mediana: {fmt_td(pr_mttr)}")

    if args.json:
        summary = {
            "periodo": {"desde": since.isoformat(), "hasta": until.isoformat(), "semanas": round(weeks, 2)},
            "deployment_frequency": {"exitosos": len(ok), "por_semana": round(df, 3), "categoria": classify_df(df)},
            "change_failure_rate": {"fallidos": len(deploys) - len(ok), "intentos": len(deploys),
                                    "porcentaje": round(cfr, 1), "categoria": classify_cfr(cfr)},
            "change_lead_time": {"mediana_horas": round(lt_median, 2) if lt_median else None,
                                 "categoria": classify_lt(lt_median) if lt_median else None,
                                 "prs": [{**r, "primer_commit": r["primer_commit"].isoformat(),
                                          "merge": r["merge"].isoformat(), "deploy": r["deploy"].isoformat(),
                                          "horas": round(r["horas"], 2)} for r in lt_rows],
                                 "prs_sin_desplegar": len(lt_pending)},
            "mttr": {"mediana_horas": round(mttr, 2) if mttr else None,
                     "categoria": classify_mttr(mttr) if mttr else None,
                     "episodios": [{**e, "inicio": e["inicio"].isoformat(),
                                    "fin": e["fin"].isoformat() if e["fin"] else None,
                                    "horas": round(e["horas"], 2)} for e in eps],
                     "mediana_ramas_pr_horas": round(pr_mttr, 2) if pr_mttr else None},
        }
        args.json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
