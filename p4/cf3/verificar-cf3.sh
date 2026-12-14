#!/usr/bin/env bash
set -e

LOG_FILE="evidencia_cf3.txt"
exec > >(tee -i "$LOG_FILE") 2>&1

echo "============================================================"
echo " VERIFICACIÓN CF3 - PATRÓN DE CLÚSTER (MONGODB REPLICA SET)"
echo "============================================================"

echo -e "\n[1] Estado inicial del clúster (1 PRIMARY + 2 SECONDARY):"
docker exec agr-mongo-node1 mongosh --quiet --eval '
  rs.status().members.map(m => ({ name: m.name, stateStr: m.stateStr, health: m.health }))
'

echo -e "\n[2] Insertando voto de prueba en el nodo PRIMARY..."
docker exec agr-mongo-node1 mongosh --quiet agora_votes --eval '
  db.votes_cf3_test.insertOne({
    electionId: "eleccion-2026",
    voterHash: "hash-votante-001",
    candidate: "Opcion A",
    timestamp: new Date()
  })
'

echo -e "\n[3] Verificando replicación de estado en SECONDARY (mongo-node2):"
docker exec agr-mongo-node2 mongosh --quiet agora_votes --eval '
  db.getMongo().setReadPref("secondaryPreferred");
  db.votes_cf3_test.find({}, {_id: 0}).toArray();
'

echo -e "\n[4] SIMULANDO FALLO: Deteniendo nodo PRIMARY (agr-mongo-node1)..."
docker stop agr-mongo-node1
echo "Esperando 12 segundos para detección por heartbeat y elección de nuevo PRIMARY..."
sleep 12

echo -e "\n[5] Estado del clúster tras la caída del PRIMARY (Failover automático):"
docker exec agr-mongo-node2 mongosh --quiet --eval '
  rs.status().members.map(m => ({ name: m.name, stateStr: m.stateStr, health: m.health }))
'

echo -e "\n[6] Escribiendo nuevo voto mientras node1 está caído (Continuidad de servicio):"
docker exec agr-mongo-node2 mongosh --quiet agora_votes --eval '
  db.votes_cf3_test.insertOne({
    electionId: "eleccion-2026",
    voterHash: "hash-votante-002",
    candidate: "Opcion B",
    timestamp: new Date()
  })
'

echo -e "\n[7] RECUPERACIÓN: Reiniciando agr-mongo-node1 y verificando resincronización..."
docker start agr-mongo-node1
sleep 10

echo -e "\n[8] Datos totales en mongo-node1 tras reincorporarse al clúster:"
docker exec agr-mongo-node1 mongosh --quiet agora_votes --eval '
  db.getMongo().setReadPref("primaryPreferred");
  db.votes_cf3_test.find({}, {_id: 0}).toArray();
'

echo -e "\n============================================================"
echo " PRUEBA CF3 COMPLETADA EXITOSAMENTE"
echo "============================================================"