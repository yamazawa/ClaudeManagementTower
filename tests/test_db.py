from sqlalchemy.orm import sessionmaker

from core.db import init_db, make_engine
from core.models import Project


def _table_names(engine) -> set[str]:
    with engine.connect() as conn:
        return {row[0] for row in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_init_db_drops_tables_of_removed_features(tmp_path):
    engine = make_engine(str(tmp_path / "test.db"))
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE idea_sessions (id INTEGER PRIMARY KEY, project_id INTEGER)")
        conn.exec_driver_sql(
            "CREATE TABLE idea_jobs (id INTEGER PRIMARY KEY, project_id INTEGER,"
            " idea_session_id INTEGER REFERENCES idea_sessions(id), status VARCHAR)"
        )
        conn.exec_driver_sql(
            "CREATE TABLE ideas (id INTEGER PRIMARY KEY, project_id INTEGER,"
            " source_job_id INTEGER REFERENCES idea_jobs(id))"
        )
        conn.exec_driver_sql("INSERT INTO idea_sessions (id, project_id) VALUES (1, 1)")
        conn.exec_driver_sql("INSERT INTO idea_jobs (id, project_id, idea_session_id, status) VALUES (1, 1, 1, 'succeeded')")
        conn.exec_driver_sql("INSERT INTO ideas (id, project_id, source_job_id) VALUES (1, 1, 1)")

    init_db(bind=engine)
    init_db(bind=engine)

    assert _table_names(engine).isdisjoint({"idea_sessions", "idea_jobs", "ideas"})


def test_init_db_deletes_drafts_of_removed_features(tmp_path):
    engine = make_engine(str(tmp_path / "test.db"))
    init_db(bind=engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO input_drafts (kind, target_id, content, updated_at) VALUES ('idea', 1, 'x', '2026-01-01')")
        conn.exec_driver_sql("INSERT INTO input_drafts (kind, target_id, content, updated_at) VALUES ('cli', 1, 'y', '2026-01-01')")

    init_db(bind=engine)

    with engine.connect() as conn:
        kinds = [row[0] for row in conn.exec_driver_sql("SELECT kind FROM input_drafts")]
    assert kinds == ["cli"]


def test_init_db_adds_title_and_state_to_existing_cli_sessions(tmp_path):
    engine = make_engine(str(tmp_path / "test.db"))
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE cli_sessions (id INTEGER PRIMARY KEY, project_id INTEGER, status VARCHAR)")
        conn.exec_driver_sql("INSERT INTO cli_sessions (id, project_id, status) VALUES (1, 1, 'idle')")

    init_db(bind=engine)

    with engine.connect() as conn:
        row = conn.exec_driver_sql("SELECT title, state FROM cli_sessions WHERE id = 1").one()
    assert tuple(row) == ("", "open")


def test_init_db_adds_display_name_and_description_to_existing_projects(tmp_path):
    engine = make_engine(str(tmp_path / "test.db"))
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE projects (id INTEGER PRIMARY KEY, name VARCHAR, github_repo VARCHAR,"
            " repo_path VARCHAR, default_branch VARCHAR, created_at DATETIME)"
        )
        conn.exec_driver_sql("INSERT INTO projects (id, name) VALUES (1, 'p')")

    init_db(bind=engine)

    with engine.connect() as conn:
        row = conn.exec_driver_sql("SELECT display_name, description FROM projects WHERE id = 1").one()
    assert tuple(row) == ("", "")


def test_init_db_adds_removed_to_existing_projects(tmp_path):
    engine = make_engine(str(tmp_path / "test.db"))
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE projects (id INTEGER PRIMARY KEY, name VARCHAR, github_repo VARCHAR,"
            " repo_path VARCHAR, default_branch VARCHAR, created_at DATETIME)"
        )
        conn.exec_driver_sql("INSERT INTO projects (id, name) VALUES (1, 'p')")

    init_db(bind=engine)

    with engine.connect() as conn:
        row = conn.exec_driver_sql("SELECT removed FROM projects WHERE id = 1").one()
    assert tuple(row) == (0,)


def test_init_db_adds_after_message_id_to_existing_cli_created_mrs(tmp_path):
    engine = make_engine(str(tmp_path / "test.db"))
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE cli_created_mrs (id INTEGER PRIMARY KEY, cli_session_id INTEGER,"
            " subtask_id INTEGER, created_at DATETIME)"
        )
        conn.exec_driver_sql("INSERT INTO cli_created_mrs (id, cli_session_id, subtask_id) VALUES (1, 1, 1)")

    init_db(bind=engine)

    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT after_message_id FROM cli_created_mrs WHERE id = 1").scalar() is None


def test_write_and_read_project(tmp_path):
    engine = make_engine(str(tmp_path / "test.db"))
    init_db(bind=engine)
    session_factory = sessionmaker(bind=engine)

    with session_factory() as session:
        session.add(
            Project(
                name="テストプロジェクト",
                github_repo="yamazawa/claude-tower-test-repo",
                repo_path="C:/git/claude-tower-test-repo",
                default_branch="master",
            )
        )
        session.commit()

    with session_factory() as session:
        project = session.query(Project).one()
        assert project.name == "テストプロジェクト"
        assert project.github_repo == "yamazawa/claude-tower-test-repo"
