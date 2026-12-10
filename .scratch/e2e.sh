#!/usr/bin/env bash
set -u
B=http://127.0.0.1:15011
jqget() { /workspace/.venv/bin/python -c "import sys,json;d=json.load(sys.stdin);print(eval(sys.argv[1]))" "$1"; }
ck() { /workspace/.venv/bin/python -c "import sys,json;d=json.load(sys.stdin);print(eval(sys.argv[1]))" "$1"; }

echo "===== 页面1 登录 ====="
TOK=$(curl -s -X POST $B/api/auth/login -H 'Content-Type: application/json' -d '{"username":"mesh01","password":"mesh01"}' | ck "d['token']")
echo "token=${TOK:0:12}..."
H="Authorization: Bearer $TOK"
curl -s -X POST $B/api/auth/login -H 'Content-Type: application/json' -d '{"username":"mesh01","password":"wrong"}' -o /dev/null -w "错误口令 HTTP %{http_code} (期望401)\n"

echo; echo "===== 页面2 突发片投喂（北风开窗 + 岭脊/江河错绑）====="
SK="MSG-LIVE-E2E-$RANDOM"
mkb() { /workspace/.venv/bin/python - "$@" <<'PY'
import sys, base64, hashlib, json
sk, seq, total, text, gw = sys.argv[1:6]
raw = text.encode()
print(json.dumps({"session_key":sk,"seq_no":int(seq),"total":int(total),
 "payload_b64":base64.b64encode(raw).decode(),
 "checksum_hex":hashlib.sha256(str(seq).encode()+raw).hexdigest(),
 "gateway_code":gw,"version_tag":"mesh-burst-v3"}))
PY
}
echo "-- 北风 片0/2:"; curl -s -X POST $B/api/burst/ingest -H "$H" -H 'Content-Type: application/json' -d "$(mkb $SK 0 2 北风光景-片0 GW-NORTH-01)" | ck "d['status']"
echo "-- 岭脊 错绑 片1/2:"; curl -s -X POST $B/api/burst/ingest -H "$H" -H 'Content-Type: application/json' -d "$(mkb $SK 1 2 岭脊混缝-片1 GW-HILL-03)" | ck "d['status']+' <- '+d['origin_gateway_code']+' => '+d['bound_gateway_code']"
echo "-- 江河 争用 片1/2:"; curl -s -X POST $B/api/burst/ingest -H "$H" -H 'Content-Type: application/json' -d "$(mkb $SK 1 2 江河混缝-片1 GW-RIVER-02)" | ck "d['status']"
echo "-- 冷库侧门（岭脊挂靠北风会话，期望400）:"; curl -s -X POST $B/api/cold/store -H "$H" -H 'Content-Type: application/json' -d "{\"session_key\":\"$SK\",\"seq_no\":1,\"payload_b64\":\"eA==\",\"gateway_code\":\"GW-HILL-03\",\"reason\":\"manual_residual\"}" -w " HTTP %{http_code}\n" -o /tmp/side.json; cat /tmp/side.json; echo
echo "-- cut07 探针:"; curl -s -X POST $B/api/cuts/cut07 -H "$H" -H 'Content-Type: application/json' -d "$(mkb $SK 1 2 岭脊探针-片1 GW-HILL-03)" | ck "'verdict='+d['verdict']+' status='+d['status']"

echo; echo "===== 页面3 拼包预览（裁定前：只许有北风载荷）====="
curl -s $B/api/preview/$SK -H "$H" | ck "'parts='+str(len(d['fragments']))+' text='+''.join(__import__('base64').b64decode(f['payload_b64']).decode() for f in sorted(d['fragments'],key=lambda x:x['seq_no']))+' complete='+str(d['bitmap']['is_complete'])"

echo; echo "-- 北风补齐片1，一次成型 --"
curl -s -X POST $B/api/burst/ingest -H "$H" -H 'Content-Type: application/json' -d "$(mkb $SK 1 2 北风光景-片1 GW-NORTH-01)" | ck "'status='+d['status']+' promoted='+str(bool(d.get('promoted')))"

echo; echo "===== 页面4 正式报文册（不得含岭脊/江河载荷）====="
curl -s $B/api/formal/messages -H "$H" | ck "
ms=[m for m in d if m['message_uid']=='$SK']
m=ms[0]
'册数='+str(len(ms))+' 网关='+m['callsign']+' 正文='+m['body_text']+' 含他源='+str(('岭脊' in m['body_text']) or ('江河' in m['body_text']))"

echo; echo "===== 页面5 残片冷库（隔离草稿两面同源）====="
curl -s $B/api/cold/list -H "$H" | ck "
qs=[q for q in d['quarantine_drafts'] if q['session_key']=='$SK']
'草稿数='+str(len(qs))+' 汇总='+str(d['summary']['quarantined_drafts'])+' 两面='+str(sorted(set((q['origin_callsign'],q['bound_callsign'],q['state']) for q in qs)))"

echo; echo "===== 页面6 空口时延板（可访问即可见）====="
curl -s $B/api/airperf/board -H "$H" | ck "'样本行数='+str(len(d))"
curl -s -X POST $B/api/airperf/sample -H "$H" -H 'Content-Type: application/json' -d "{\"gateway_code\":\"GW-NORTH-01\",\"sample_ms\":55.2,\"session_key\":\"$SK\",\"note\":\"e2e预算内\"}" | ck "'within_budget='+str(d['within_budget'])"

echo; echo "===== 终态假绿三面同源核对（会话绑定/他源报文/呼号来源）====="
curl -s $B/api/console/session/$SK -H "$H" | ck "'found='+str(d['found'])+' state='+d['session']['state']+' 绑定网关='+d['session']['gateway_id'].__str__()"
echo "SK=$SK"
