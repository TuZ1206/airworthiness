"""Run the same synthetic questions on SQLite and a fresh loopback-only Neo4j instance."""
import argparse
import json
import math
from pathlib import Path
import queue
import secrets
import sqlite3
import statistics
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager

from .fixtures import DATA, HERE, authorized

SQL = {
    "requirements": """SELECT n.id FROM edge e JOIN node n ON e.dst=n.id
                       WHERE e.src=:arg AND e.kind='requires' AND n.kind='requirement'""",
    "clauses": """SELECT n.id FROM edge e JOIN node n ON e.dst=n.id
                  WHERE e.src=:arg AND e.kind='verifies' AND n.kind='clause'""",
    "cross_chapter": """SELECT other.id||':'||other.chapter||':'||e.kind||':'||
                        CASE e.src WHEN root.id THEN 'out' ELSE 'in' END
                        FROM node root JOIN edge e ON root.id IN (e.src,e.dst)
                        JOIN node other ON other.id=CASE e.src WHEN root.id THEN e.dst ELSE e.src END
                        WHERE root.id=:arg AND root.chapter<>other.chapter""",
    "impact": """SELECT 'node:'||id FROM node WHERE source=:arg UNION
                 SELECT 'edge:'||e.id FROM edge e JOIN node a ON a.id=e.src JOIN node b ON b.id=e.dst
                 WHERE :arg IN (a.source,b.source,e.source)""",
}
CYPHER = {
    "requirements": """MATCH (:Trial {id:$arg})-[:LINK {kind:'requires'}]->(n:Trial {kind:'requirement'})
                       RETURN n.id AS value""",
    "clauses": """MATCH (:Trial {id:$arg})-[:LINK {kind:'verifies'}]->(n:Trial {kind:'clause'})
                  RETURN n.id AS value""",
    "cross_chapter": """MATCH (root:Trial {id:$arg})-[e:LINK]-(n:Trial) WHERE root.chapter<>n.chapter
                        RETURN n.id+':'+n.chapter+':'+e.kind+':'+
                        CASE WHEN startNode(e)=root THEN 'out' ELSE 'in' END AS value""",
    "impact": """MATCH (n:Trial {source:$arg}) RETURN 'node:'+n.id AS value UNION
                 MATCH (a:Trial)-[e:LINK]->(b:Trial) WHERE $arg IN [a.source,b.source,e.source]
                 RETURN 'edge:'+e.id AS value""",
}


@contextmanager
def sqlite_trial(nodes, edges):
    db = sqlite3.connect(":memory:")
    try:
        db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE node(id TEXT PRIMARY KEY,chapter TEXT,kind TEXT,source TEXT);
            CREATE TABLE edge(id TEXT PRIMARY KEY,src TEXT REFERENCES node,dst TEXT REFERENCES node,
                              kind TEXT,source TEXT);
            CREATE INDEX outgoing ON edge(src,kind);
            CREATE INDEX incoming ON edge(dst,kind);
        """)
        db.executemany("INSERT INTO node VALUES(:id,:chapter,:kind,:source)", nodes)
        db.executemany("INSERT INTO edge VALUES(:id,:src,:dst,:kind,:source)", edges)
        db.commit()

        def query(key, arg):
            return sorted(row[0] for row in db.execute(SQL[key], {"arg": arg}))

        def withdraw():
            with db:
                db.execute("""DELETE FROM edge WHERE source='LAB-A'
                              OR src IN (SELECT id FROM node WHERE source='LAB-A')
                              OR dst IN (SELECT id FROM node WHERE source='LAB-A')""")
                db.execute("DELETE FROM node WHERE source='LAB-A'")

        yield query, withdraw, {"version": sqlite3.sqlite_version, "transport": "in-process"}
    finally:
        db.close()


@contextmanager
def local_process(work, libs):
    """Use a child in a unique empty home. Pass the secret by pipe, never by command-line or logs."""
    if not (libs / "neo4j-5.26.35.jar").is_file():
        raise FileNotFoundError("Expected the pinned Maven dependencies in server-libs")
    with tempfile.TemporaryDirectory(dir=work, prefix="isolated-") as home:
        command = ["java", "-Xmx512m", f"-Djava.io.tmpdir={home}", f"-Duser.home={home}",
                   "-cp", str(libs / "*"), str(HERE / "LabNeo4j.java")]
        process = subprocess.Popen(command, cwd=home, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
        secret = secrets.token_hex(32)
        ready = queue.Queue()
        try:
            process.stdin.write(secret + "\n")
            process.stdin.flush()
            threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True).start()
            line = ready.get(timeout=120).strip()
            if not line.startswith("READY ") or not line[6:].isdigit() or not 1 <= int(line[6:]) <= 65535:
                raise RuntimeError("Neo4j failed to start in its isolated home")
            yield "bolt://127.0.0.1:" + line[6:], secret
        finally:
            try:
                process.stdin.close()
            except BrokenPipeError:
                pass
            try:
                process.wait(timeout=45)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            process.stdout.close()


@contextmanager
def neo4j_trial(nodes, edges, work):
    import neo4j

    with local_process(work, work / "server-libs") as (uri, secret):
        with neo4j.GraphDatabase.driver(uri, auth=("neo4j", secret), telemetry_disabled=True,
                                        connection_timeout=10) as driver, driver.session(database="neo4j") as session:
            version = driver.get_server_info().agent
            if version != "Neo4j/5.26.35" or session.run("MATCH (n) RETURN count(n)").single()[0]:
                raise RuntimeError("Unexpected server or nonempty instance")
            session.run("CREATE CONSTRAINT trial_id FOR (n:Trial) REQUIRE n.id IS UNIQUE").consume()
            session.run("UNWIND $rows AS r CREATE (n:Trial) SET n=r", rows=nodes).consume()
            result = session.run("""UNWIND $rows AS r MATCH (a:Trial {id:r.src}), (b:Trial {id:r.dst})
                                    CREATE (a)-[e:LINK]->(b) SET e=r RETURN count(e)""", rows=edges)
            if result.single()[0] != len(edges):
                raise RuntimeError("A synthetic relationship was not loaded")

            def query(key, arg):
                return sorted(record["value"] for record in session.run(CYPHER[key], arg=arg))

            def withdraw():
                with session.begin_transaction() as tx:
                    tx.run("MATCH (:Trial)-[e:LINK {source:'LAB-A'}]->(:Trial) DELETE e").consume()
                    tx.run("MATCH (n:Trial {source:'LAB-A'}) DETACH DELETE n").consume()
                    tx.commit()

            yield query, withdraw, {"version": version, "driver": neo4j.__version__,
                                    "transport": "Bolt on 127.0.0.1 with ephemeral authentication"}


def evaluate(context, repeat=20):
    started = time.perf_counter()
    with context as (query, withdraw, description):
        description["setup_ms"] = round((time.perf_counter() - started) * 1000, 3)
        rows = []
        for key, question, arg, expected, _ in DATA["queries"]:
            times = []
            for trial in range(repeat + 1):
                start = time.perf_counter_ns()
                values = query(key, arg)
                ms = (time.perf_counter_ns() - start) / 1e6
                if trial:
                    times.append(ms)
                if values != sorted(expected):
                    raise AssertionError(f"{key}: returned {values}, expected {expected}")
            rows.append(dict(key=key, question=question, expected=sorted(expected), actual=values,
                             median_ms=round(statistics.median(times), 5),
                             p95_ms=round(sorted(times)[math.ceil(.95 * repeat) - 1], 5)))
        withdraw()
        for row, (key, _, arg, _, expected) in zip(rows, DATA["queries"], strict=True):
            row["after_withdrawal"] = query(key, arg)
            if row["after_withdrawal"] != sorted(expected):
                raise AssertionError(f"revocation mismatch for {key}")
    return dict(**description, samples_per_query=repeat, exact_matches=len(rows),
                withdrawal_exact_matches=len(rows), results=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--neo4j", action="store_true")
    args = parser.parse_args()
    sources, nodes, edges = authorized()
    report = dict(notice=DATA["notice"], sources=len(sources), nodes=len(nodes), edges=len(edges),
                  sqlite=evaluate(sqlite_trial(nodes, edges)))
    if args.neo4j:
        report["neo4j"] = evaluate(neo4j_trial(nodes, edges, args.work.resolve()))
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / ("graph-comparison.json" if args.neo4j else "sqlite-only.json")
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
