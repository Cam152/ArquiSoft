#!/usr/bin/env bash
# p4/perf/seed.sh · votantes de carga para la carga de voto (R2 del P3) y la carga constante (r5-steady) en k3s.
#
#   p4/perf/seed.sh seed     siembra VOTERS votantes (por defecto 40000: 9000001 ... 9040000, clave 123456) en
#                            agr-auth-db. Idempotente; también limpia el bloqueo de cuenta de S4 de esos votantes.
#   p4/perf/seed.sh reset    borra la participación (ballots_cast) de los votantes de carga en agr-voters-db, para
#                            que puedan votar otra vez. Los votos anónimos y los conteos quedan (PLAN_P4 §6: "antes de
#                            cada R2 se borran las participaciones de los votantes de carga").
#   p4/perf/seed.sh check    cuántos votantes de carga hay y cuántos ya votaron.
#
# Corre psql dentro de los pods de las bases (kubectl exec), con el usuario y la base de sus variables de entorno, así
# que no necesita contraseñas ni abrir puertos, y las NetworkPolicies de S3 no lo afectan.
# Variables: KUBECTL (kubectl; en Windows "wsl kubectl"), NS (agora), VOTERS (40000), PREFIX (9).
set -euo pipefail
NS=${NS:-agora}
VOTERS=${VOTERS:-40000}
PREFIX=${PREFIX:-9}
read -ra KC <<<"${KUBECTL:-kubectl}"
HERE=$(cd "$(dirname "$0")" && pwd)

psql_in() { # psql_in <pod> [args psql...]   (stdin pasa a psql)
  local pod=$1; shift
  "${KC[@]}" -n "$NS" exec -i "$pod" -- sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"' psql "$@"
}
first_id() {
  psql_in agr-auth-db-0 -tA -c "SELECT coalesce(min(id), 0) FROM voters WHERE document ~ '^${PREFIX}[0-9]{6}\$'" | tr -d '[:space:]'
}

case "${1:-}" in
  seed)
    echo ">> Sembrando $VOTERS votantes de carga (prefijo $PREFIX) en agr-auth-db"
    psql_in agr-auth-db-0 -v n="$VOTERS" -v prefix="$PREFIX" <"$HERE/seed-voters.sql"
    ;;
  reset)
    first=$(first_id)
    [[ "$first" -gt 0 ]] || { echo "No hay votantes de carga; corra primero: $0 seed" >&2; exit 1; }
    n=$(psql_in agr-voters-db-0 -tA -c "WITH d AS (DELETE FROM ballots_cast WHERE voter_id >= $first RETURNING 1) SELECT count(*) FROM d" | tr -d '[:space:]')
    echo ">> Participación de los votantes de carga reiniciada: $n filas borradas (voter_id >= $first)"
    ;;
  check)
    first=$(first_id)
    echo "votantes de carga: $(psql_in agr-auth-db-0 -tA -c "SELECT count(*) FROM voters WHERE document ~ '^${PREFIX}[0-9]{6}\$'")"
    echo "ya votaron:        $(psql_in agr-voters-db-0 -tA -c "SELECT count(*) FROM ballots_cast WHERE voter_id >= ${first:-0} AND ${first:-0} > 0")"
    ;;
  *) sed -n '2,15p' "$0"; exit 1 ;;
esac
