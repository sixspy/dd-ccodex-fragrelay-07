# 模拟旧库：先建旧 schema（无 quarantine_drafts），再用新代码 init_schema 迁移
import os, tempfile
old = tempfile.mkdtemp()
os.environ["FRAGRELAY_DB"] = os.path.join(old, "old.sqlite")
import sqlite3
from backend.fragrelay import db
db.init_schema()
# 手动删掉新表模拟旧版本库
with sqlite3.connect(db.db_path()) as c:
    c.execute("DROP TABLE IF EXISTS quarantine_drafts")
    c.commit()
    tables_before = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
assert "quarantine_drafts" not in tables_before
# 新代码启动迁移
db.init_schema()
with sqlite3.connect(db.db_path()) as c:
    cols = [r[1] for r in c.execute("PRAGMA table_info(quarantine_drafts)")]
print("迁移后新表列:", cols)
required = {"session_key","origin_gateway_id","bound_gateway_id","state","note","adjudicated_at"}
assert required <= set(cols)
# 再跑一次种子引导确认幂等
from backend.fragrelay.seed import bootstrap_database
bootstrap_database()
print("PASS: 旧库迁移与种子引导幂等")
