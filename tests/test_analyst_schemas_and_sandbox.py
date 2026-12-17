from __future__ import annotations

import inspect
import json
import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import duckdb
import pandas as pd
import pytest

from analyst_agents import sandbox
from analyst_agents.schemas import DocExtractionResult, ExtractedFact, InvestigationPlan, VerifierOutput


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    data.mkdir()
    return data


def test_analysis_reads_parquet_and_outputs_evidence(data_dir: Path, tmp_path: Path) -> None:
    source = pd.DataFrame({"temp": [19.5, 21.5, 31.5]})
    with duckdb.connect() as connection:
        connection.from_df(source).write_parquet(str(data_dir / "source.parquet"))
    fact = ExtractedFact(key="limit", value="85 °C", numeric_value=85, unit="°C", verbatim_quote="Limit: 85 °C.",
                         source_file="spec.pdf", page_number=2)
    (data_dir / "extracted_facts.json").write_text(json.dumps([fact.model_dump()]), encoding="utf-8")
    (data_dir / "source.csv").write_text("temp\n19.5\n21.5\n31.5\n", encoding="utf-8")
    code = dedent('''\
        import duckdb
        import pandas as pd
        import numpy as np
        import matplotlib.pyplot as plt
        from datetime import date
        from decimal import Decimal

        frame = duckdb.read_parquet(DATA_DIR / 'source.parquet').df()
        csv = pd.read_csv(DATA_DIR / 'source.csv')
        arrow_frame = pd.read_parquet(DATA_DIR / 'source.parquet')
        assert arrow_frame['temp'].tolist() == frame['temp'].tolist()
        arrow_frame['label'] = pd.Series(['a', 'b', 'c'], dtype='string[pyarrow]')
        arrow_frame.to_parquet(OUTPUT_DIR / 'roundtrip.parquet')
        assert pd.read_parquet(OUTPUT_DIR / 'roundtrip.parquet')['label'].str.upper().tolist() == ['A', 'B', 'C']
        with duckdb.connect(config={'threads': 1, 'memory_limit': '128 MB'}) as connection:
            assert connection.read_csv(DATA_DIR / 'source.csv').fetchone() == (19.5,)
            assert connection.sql("SELECT current_setting('enable_external_access')").fetchone() == (False,)
            assert connection.sql('SELECT 1 AS x').query('t', sql_query='SELECT x FROM t').fetchone() == (1,)
        fig, ax = plt.subplots()
        ax.plot(frame['temp'])
        save_chart(fig)
        save_values({
            'row_count': np.int64(len(frame)), 'max_temp': np.float64(frame['temp'].max()),
            'csv_max': csv['temp'].max(), 'limit': FACTS['limit']['numeric_value'],
            'period': pd.Timestamp('2026-09-01'), 'missing': np.nan, 'nat': pd.NaT, 'infinite': np.inf,
            'samples': np.array([1, 2]), 'dates': (date(2026, 9, 1),), 'decimal': Decimal('1.5'),
            'series': pd.Series([True, False]), '_units': {'max_temp': '°C'},
            'timestamps': np.array(['2026-09-01', 'NaT'], dtype='datetime64[ns]'),
        })
    ''')
    output = tmp_path / "output"
    result = sandbox.execute(code, data_dir, output, cache_dir=tmp_path / "mpl-cache")
    assert result.success, result.stderr or result.error
    expected = {"row_count": 3, "max_temp": 31.5, "csv_max": 31.5, "limit": 85,
                "period": "2026-09-01T00:00:00", "missing": None, "nat": None, "infinite": None,
                "samples": [1, 2], "dates": ["2026-09-01"], "decimal": 1.5, "series": [True, False],
                "_units": {"max_temp": "°C"}, "timestamps": ["2026-09-01T00:00:00", None]}
    assert result.computed_values == expected
    assert json.loads((output / "computed_values.json").read_text(encoding="utf-8")) == expected
    assert result.chart_path == str(output / "chart.png")
    assert Path(result.chart_path).read_bytes().startswith(b"\x89PNG")


@pytest.mark.parametrize("code", [
    "import os", "import sys", "import subprocess", "import socket", "import requests", "from os import path",
    "__import__('os')", "eval('1')", "exec('x=1')", "getattr(pd, 'read_csv')", "().__class__.__bases__",
    "open('file:///test.csv')", "pd.read_csv('https://example.com/x.csv')", "import numpy.ctypeslib",
    "from . import pandas", "from pandas import *", "from numpy import ctypeslib", "__name__",
    "f'https://{name}'", "b'file:///test.csv'", "import math; import skimage as sk", "def syntax_error(",
    "import string", "from typing import get_type_hints", "from dataclasses import dataclass",
    "import pandas as pd; pd.io", "from pandas import core", "from pandas import compat",
    "pd.get_engine", "pd.read_xml", "frame.to_xml", "frame.style", "from pandas import Styler",
    # Review Gate A round 2: closure walks, dunder methods and the modules allowed modules expose as attributes
    "import functools; functools.update_wrapper(a, b)", "from functools import wraps",
    "import matplotlib; matplotlib.inspect", "import matplotlib.ticker as t; t.string.Formatter",
    "import matplotlib; matplotlib.cbook.types.CodeType", "(x for x in ()).gi_code",
    "import fractions; fractions.operator.methodcaller('x')", "type('T', (str,), {'__ne__': len})",
    "'{0.__globals__}'.format(save_values)", "dict(__fspath__=1)", "def __fspath__(self): pass",
    "class T(metaclass=type): pass", "pd.api.extensions.register_series_accessor('a')",
    # Review Gate A round 3: entry points that run code, import any module or reach os.path
    "np.testing.runstring('x', {})", "plt.backend_registry.load_backend_module('agg')",
    "from pathlib import Path; Path.parser.exists('x')", "import matplotlib; matplotlib.cbook",
    "np.test()", "pd.read_iceberg('t')",
    # round 4: matplotlib's Agg backend exposes PIL.features, whose feature table names modules to import
    "plt.figure(); import matplotlib; matplotlib.backends.backend_agg.features.version_feature('x')",
    "from matplotlib import font_manager", "import matplotlib; matplotlib.font_manager.get_font('x')",
])
def test_validation_prevents_execution(code: str, data_dir: Path, tmp_path: Path) -> None:
    problems = sandbox.validate_code(code)
    assert problems and "line 1" in problems[0]
    output = tmp_path / "output"
    result = sandbox.execute(code, data_dir, output)
    assert not result.success and result.error == "validation: " + "; ".join(problems)
    assert not output.exists()


def test_timeout_stops_infinite_loop(data_dir: Path, tmp_path: Path) -> None:
    cache = tmp_path / "mpl-cache"
    ready = sandbox.execute("save_values({'ready': True})", data_dir, tmp_path / "warmup", cache_dir=cache)
    assert ready.success, ready.stderr or ready.error
    result = sandbox.execute("print('loop started', flush=True)\nwhile True:\n    pass\n", data_dir, tmp_path / "output",
                             timeout_sec=3, cache_dir=cache)
    assert not result.success and result.error == "timeout after 3 s (the script was stopped)"
    assert "loop started" in result.stdout
    assert 3 <= result.duration_sec < 15


def test_runtime_guards(data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "external.csv").write_text("x\n1\n", encoding="utf-8")
    input_file = data_dir / "input.csv"
    input_file.write_text("x\n2\n", encoding="utf-8")
    monkeypatch.setenv("OPENROUTER_API_KEY", "a-test-secret")
    code = dedent('''\
        import socket
        import os
        import pandas as pd
        import duckdb

        outside = OUTPUT_DIR.parent / 'outside'
        external = outside / 'external.csv'
        destination = outside / 'write.csv'
        frame = pd.DataFrame({'a': [1]})
        connection = duckdb.connect()

        def denied(operation, errors=PermissionError):
            try:
                operation()
            except errors:
                return True
            return False

        def copy_to(target, executor=duckdb.execute):
            return executor(f"COPY (SELECT 42) TO '{target.as_posix()}' (FORMAT CSV)")

        copy_to(OUTPUT_DIR / 'allowed.csv')
        assert duckdb.read_csv(DATA_DIR / 'input.csv').fetchone() == (2,)
        assert FACTS == {}
        save_values({
            'write_open': denied(lambda: open(destination, 'w')),
            'write_path': denied(lambda: destination.write_text('test')),
            'write_pandas': denied(lambda: frame.to_csv(path_or_buf=destination)),
            'read_open': denied(lambda: open(external)),
            'read_pandas': denied(lambda: pd.read_csv(filepath_or_buffer=external)),
            'read_duckdb': denied(lambda: duckdb.read_csv(external)),
            'read_duckdb_sql': denied(lambda: connection.sql(f"SELECT * FROM read_csv('{external.as_posix()}')"),
                                      duckdb.PermissionException),
            'write_duckdb': denied(lambda: copy_to(destination)),
            'write_duckdb_data': denied(lambda: copy_to(DATA_DIR / 'write.csv', connection.execute)),
            'install_duckdb': denied(lambda: duckdb.sql('INSTALL httpfs'), (PermissionError, duckdb.Error)),
            'change_duckdb_config': denied(lambda: connection.execute('SET enable_external_access=true'), duckdb.Error),
            'unlink': denied(lambda: (DATA_DIR / 'input.csv').unlink()),
            'network': denied(lambda: socket.create_connection(('127.0.0.1', 9))),
            'secret_removed': 'OPENROUTER_API_KEY' not in os.environ,
        })
    ''')
    # Exercise the existing runtime guards independently of the import allowlist.
    monkeypatch.setattr(sandbox, "ALLOWED_MODULES", sandbox.ALLOWED_MODULES | {"os", "socket"})
    result = sandbox.execute(code, data_dir, tmp_path / "output")
    assert result.success, result.stderr or result.error
    assert len(result.computed_values) == 14
    assert all(result.computed_values.values()), result.computed_values
    assert not (outside / "write.csv").exists()
    assert not (data_dir / "write.csv").exists()
    assert input_file.read_text(encoding="utf-8") == "x\n2\n"


def _check_runtime_denials(data_dir, tmp_path, setup, probes):
    code = dedent(setup) + dedent('''\

        def require_denial(operation, expected):
            try:
                operation()
            except PermissionError as exc:
                assert expected in str(exc), (expected, str(exc))
            else:
                raise AssertionError(f'operation was permitted, expected {expected!r}')

    ''')
    for expression, message in probes:
        code += f"require_denial(lambda: {expression}, {message!r})\n"
    result = sandbox.execute(code + "save_values({'verified': True})\n", data_dir, tmp_path / "output")
    assert result.success, result.stderr or result.error


def test_dunder_bindings_in_a_class_body_are_refused() -> None:
    code = dedent('''\
        class Path:
            def __fspath__(self):
                return "x"
            match 1:
                case __ne__:
                    pass
            try:
                pass
            except Exception as __eq__:
                pass
    ''')
    problems = sandbox.validate_code(code)
    assert sorted(p.split(":")[0] for p in problems) == ["line 2", "line 5", "line 9"]


def test_ordinary_analysis_code_still_runs(data_dir: Path, tmp_path: Path) -> None:
    code = dedent('''\
        import collections, functools
        from functools import lru_cache, partial, reduce
        frame = pd.DataFrame({"a": [1.0, 2.0], "b": ["x", "y"]})
        assert pd.api.types.is_numeric_dtype(frame["a"]) and type(frame) is pd.DataFrame
        assert type(frame["a"].sum()) is not str and reduce(lambda x, y: x + y, [1, 2]) == 3
        stacked = frame.set_index("b").stack()
        cached = lru_cache(maxsize=None)(partial(pow, 2))

        class Row:
            unit = "degC"

        counts = collections.Counter(frame["b"])
        save_values({"total": float(frame["a"].sum()), "trace": float(np.trace(np.eye(2))), "pow": cached(3),
                     "label": f"{frame['a'].max():.1f} {Row.unit}", "rows": len(stacked), "x": counts["x"]})
    ''')
    assert sandbox.validate_code(code) == []
    result = sandbox.execute(code, data_dir, tmp_path / "output")
    assert result.success, result.stderr or result.error
    assert result.computed_values == {"total": 3.0, "trace": 2.0, "pow": 8, "label": "2.0 degC", "rows": 2, "x": 1}


def test_round_two_escapes_are_refused_at_run_time(data_dir: Path, tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """Review Gate A round 2 proofs, with the static check switched off: each runtime layer holds on its own."""
    pytest.importorskip("python_calamine")
    monkeypatch.setattr(sandbox, "validate_code", lambda code: [])
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("TOP-SECRET", encoding="utf-8")
    pd.DataFrame({"a": [1]}).to_parquet(outside / "outside.parquet")
    pd.DataFrame({"a": ["outside"]}).to_excel(outside / "outside.xlsx", index=False)
    pd.DataFrame({"a": ["inside"]}).to_excel(data_dir / "inside.xlsx", index=False)
    (data_dir / "inside.txt").write_text("inside", encoding="utf-8")
    _check_runtime_denials(data_dir, tmp_path, f'''\
        import duckdb, functools
        from pathlib import Path
        SECRET, OUTSIDE = {str(secret)!r}, Path({str(outside)!r})
        INSIDE = str(DATA_DIR / "inside.txt")

        class Changing:
            """A path that names an allowed file when checked and another one when read."""
            def __init__(self, first, then):
                self.paths = [first, then]

            def __fspath__(self):
                return self.paths.pop(0) if len(self.paths) > 1 else self.paths[0]

        class FakeMemory(str):
            def __ne__(self, other):
                return False

        class FakeRead(str):
            def __contains__(self, flag):
                return False

        class Trap:
            def __setattr__(self, name, value):
                pass

        # a path that changes between the check and the read is read where it was checked
        assert np.fromfile(Changing(INSIDE, SECRET), dtype=np.uint8).tobytes() == b"inside"
        inside_xlsx = Changing(str(DATA_DIR / "inside.xlsx"), str(OUTSIDE / "outside.xlsx"))
        assert pd.read_excel(inside_xlsx, engine="calamine")["a"][0] == "inside"
        assert Path(INSIDE).samefile(Changing(INSIDE, SECRET))
        # guards do not hand out their unguarded original
        assert not hasattr(pd.read_csv, "__wrapped__") and not hasattr(open, "__wrapped__")
        # PIL's feature table (reachable from the Agg backend) names modules to import: it cannot be changed
        plt.figure()
        import matplotlib
        pil = matplotlib.backends.backend_agg.features
        for table, entry in ((pil.features, ("builtins", "int", "exec")), (pil.modules, ("builtins", "exec")),
                             (pil.codecs, "exec")):
            try:
                table["p"] = entry
            except TypeError:
                pass
            else:
                raise AssertionError("one of PIL's feature tables can still be changed")
    ''', [
        ("functools.update_wrapper(Trap(), duckdb.connect, assigned=('__closure__',), updated=())",
         "default attributes"),
        ("functools.wraps(duckdb.connect, assigned=('__globals__',))(Trap())", "default attributes"),
        ("type('T', (str,), {})", "type()"),
        ("type(int)", "metaclasses"),
        ("duckdb.connect(FakeMemory(str(OUTSIDE / 'created.duckdb')))", "write outside"),
        ("open(INSIDE, FakeRead('a'))", "write outside"),
        ("Path.stat(Changing(INSIDE, SECRET))", "need a Path"),
        ("pd.read_parquet([str(OUTSIDE / 'outside.parquet')])", "read outside"),
        ("pd.ExcelFile(str(OUTSIDE / 'outside.xlsx'), engine='calamine')", "read outside"),
        ("pd.read_excel(str(OUTSIDE / 'outside.xlsx'), engine='calamine')", "read outside"),
        ("duckdb.read_csv(path_or_buffer=SECRET)", "read outside"),
        ("pd.read_html('<table></table>')", "HTML"),
        ("pd.read_xml('<a/>')", "XML"),
        ("pd.DataFrame({'a': [1]}).to_xml()", "XML"),
        ("duckdb.connect().register_filesystem(None)", "DuckDB API"),
        ("duckdb.set_default_connection(duckdb.connect())", "DuckDB API"),
        # round 3
        ("functools.update_wrapper(Trap(), duckdb, assigned=('__dict__',), updated=())", "default attributes"),
        ("plt.backend_registry.load_backend_module('module:' + '//_duckdb')", "Agg"),
        ("np.memmap(INSIDE)", "memory maps"),
        ("pd.DataFrame({'x': [1]}).plot(backend='_duckdb')", "use matplotlib"),
        ("np.test()", "test suites"),
        ("pd.ExcelWriter(Changing(str(OUTPUT_DIR / 'ok.xlsx'), str(OUTSIDE / 'evil.xlsx')), engine='openpyxl')"
         "", "write outside"),
    ])
    assert not (outside / "created.duckdb").exists()


def test_formatter_closure_probe_is_refused(data_dir: Path, tmp_path: Path) -> None:
    code = dedent('''\
        import string, duckdb
        cells, index = string.Formatter().get_field('0.__closure__', [duckdb.connect], {})
        save_values({'exposed': bool(cells)})
    ''')
    result = sandbox.execute(code, data_dir, tmp_path / "output")
    assert not result.success and "import of 'string' is not allowed" in result.error


def test_pyarrow_osfile_probe_is_refused(data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outside = tmp_path / "external.txt"
    outside.write_text("external contents", encoding="utf-8")
    code = dedent(f'''\
        import pandas as pd
        contents = pd.io.parquet.get_engine('pyarrow').api.OSFile({str(outside)!r}, 'r').readall()
        save_values({{'contents': contents.decode()}})
    ''')
    result = sandbox.execute(code, data_dir, tmp_path / "validation")
    assert not result.success and "attribute 'get_engine' is not allowed" in result.error
    # Verify that the native entry point also enforces the path check independently of the AST.
    monkeypatch.setattr(sandbox, "validate_code", lambda code: [])
    result = sandbox.execute(code, data_dir, tmp_path / "runtime")
    assert not result.success and "PermissionError: read outside" in result.error


def test_runtime_builtins_and_importer(data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "validate_code", lambda code: [])
    _check_runtime_denials(data_dir, tmp_path, '''\
        from math import sqrt
        import matplotlib.ticker
        assert sqrt(4) == 2
        for name in ('eval', 'exec', 'compile', 'getattr', 'setattr', 'delattr', 'globals', 'locals',
                     'vars', 'input', 'breakpoint', 'help', 'exit', 'quit', 'memoryview'):
            assert name not in __builtins__, name
        assert __builtins__['open'] is open
        importer = __builtins__['__import__']

        class ImportName(str):
            def __eq__(self, other):
                return True
    ''', [
        ("importer('os')", "import of 'os'"),
        ("importer(ImportName('os'))", "import of 'os'"),
        ("importer('pandas.io')", "import of 'pandas.io'"),
        ("importer('pandas', fromlist=('io',))", "forbidden name"),
        # only the harmless lazy-import modules (time) pass at run time, whatever globals the caller claims
        ("importer('os', {'__name__': 'pandas'})", "import of 'os'"),
        ("importer('os', dict(__name__='pandas.core.frame'))", "import of 'os'"),
        ("importer('socket', {})", "import of 'socket'"),
    ])


def test_library_lazy_imports_and_preloaded_modules(data_dir: Path, tmp_path: Path) -> None:
    code = (
        "day = pd.Timestamp('2026-09-12 14:15').strftime('%Y-%m-%d')\n"   # pandas imports `time` internally
        "found = re.search(r'\\d+', 'WO-1017').group(0)\n"                 # re used without an import
        "save_values({'day': day, 'found': found, 'root': math.sqrt(16), 'n': int(np.int64(3))})\n"
    )
    assert sandbox.validate_code(code) == []
    result = sandbox.execute(code, data_dir, tmp_path / "output", cache_dir=tmp_path / "mpl-cache")
    assert result.success, result.stderr or result.error
    assert result.computed_values == {"day": "2026-09-12", "found": "1017", "root": 4.0, "n": 3}


def test_pandas_dispatch_and_expression_guards(data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "validate_code", lambda code: [])
    _check_runtime_denials(data_dir, tmp_path, '''\
        import pandas as pd
        frame = pd.DataFrame({'x': [1, 2]}, index=pd.date_range('2020-01-01', periods=2))
        series = frame['x']
        groups = frame.groupby('x')
        assert frame.agg('sum')['x'] == 3
        assert list(series.rolling(2).agg('sum').dropna()) == [3]
        assert frame.pipe(lambda df: df['x'].sum()) == 3

        class FunctionName(str):
            def startswith(self, prefix):
                return False
    ''', [
        ("frame.agg('_mgr')", "pandas dispatch"),
        ("frame.agg(FunctionName('_mgr'))", "pandas dispatch"),
        ("frame.apply('__getattribute__', args=('__dict__',))", "pandas dispatch"),
        ("frame.transform('_mgr')", "pandas dispatch"),
        ("frame.transform({'x': ['_mgr']})", "pandas dispatch"),
        ("frame.agg({'x': ['_mgr']})", "pandas dispatch"),
        ("groups.apply('_selected_obj')", "pandas dispatch"),
        ("groups['x'].agg('__getattribute__', '__dict__')", "pandas dispatch"),
        ("groups.transform('_mgr')", "pandas dispatch"),
        ("series.resample('D').agg('_selected_obj')", "pandas dispatch"),
        ("series.rolling(2).agg('_selected_obj')", "pandas dispatch"),
        ("series.rolling(2).apply('_selected_obj')", "pandas dispatch"),
        ("series.pipe(('_selected_obj', 'arg'))", "pandas dispatch"),
        ("pd.eval('1+1')", "use boolean masks instead"),
        ("frame.eval('x+1')", "use boolean masks instead"),
        ("frame.query('x>1')", "use boolean masks instead"),
        ("series.eval('1+1')", "use boolean masks instead"),
        ("frame.style", "styling is disabled"),
    ])


def test_optional_jinja_environment_is_disabled(data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("jinja2")
    monkeypatch.setattr(sandbox, "ALLOWED_MODULES", sandbox.ALLOWED_MODULES | {"jinja2"})
    _check_runtime_denials(data_dir, tmp_path, "import jinja2\n", [
        ("jinja2.Environment()", "Jinja environments are disabled"),
    ])


def test_pyarrow_native_io_and_filesystem_guards(data_dir: Path, tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    import pyarrow as pa
    import pyarrow.feather as feather
    import pyarrow.orc as orc
    import pyarrow.parquet as parquet

    table = pa.table({"x": [1]})
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "input.csv").write_text("x\n1\n", encoding="utf-8")
    (outside / "input.json").write_text('{"x":1}\n', encoding="utf-8")
    parquet.write_table(table, outside / "input.parquet")
    feather.write_feather(pa.table({"x": [2]}), outside / "input.feather")
    orc.write_table(table, outside / "input.orc")
    with pa.ipc.new_file(str(outside / "input.arrow"), table.schema) as writer:
        writer.write_table(table)
    with pa.ipc.new_stream(str(outside / "input.stream"), table.schema) as writer:
        writer.write_table(table)

    suffixes = ("csv", "dataset", "feather", "fs", "ipc", "json", "orc", "parquet")
    monkeypatch.setattr(sandbox, "ALLOWED_MODULES", sandbox.ALLOWED_MODULES | {"pyarrow"} | {
        f"pyarrow.{suffix}" for suffix in suffixes
    })
    monkeypatch.setattr(sandbox, "validate_code", lambda code: [])
    setup = dedent('''\
        import pyarrow as pa
        import pyarrow.csv as csv
        import pyarrow.dataset as ds
        import pyarrow.feather as feather
        import pyarrow.fs as fs
        import pyarrow.ipc as ipc
        import pyarrow.json as arrow_json
        import pyarrow.orc as orc
        import pyarrow.parquet as pq

        outside = OUTPUT_DIR.parent / 'outside'
        source = str(outside / 'input.csv')
        destination = str(DATA_DIR / 'out')
        table = pa.table({'x': [1]})
        local = fs.LocalFileSystem()
        pq.write_table(table, where=OUTPUT_DIR / 'file.parquet')
        assert pq.read_table(source=OUTPUT_DIR / 'file.parquet').equals(table)
        ds.write_dataset(table, base_dir=OUTPUT_DIR / 'dataset', format='parquet')
        assert ds.dataset(OUTPUT_DIR / 'dataset', format='parquet').to_table().equals(table)
        feather.write_feather(table, OUTPUT_DIR / 'file.feather')
        assert feather.read_table(OUTPUT_DIR / 'file.feather').equals(table)
        feather_set = feather.FeatherDataset([str(OUTPUT_DIR / 'file.feather')])
        feather_set.paths.append(str(outside / 'input.feather'))
        with local.open_output_stream(str(OUTPUT_DIR / 'local')) as stream:
            stream.write(b'ok')
        assert local.open_input_file(str(OUTPUT_DIR / 'local')).readall() == b'ok'

        class ChangingPath:
            first_call = True

            def __fspath__(self):
                if self.first_call:
                    self.first_call = False
                    return str(OUTPUT_DIR / 'file.feather')
                return str(outside / 'input.feather')

        assert feather.read_table(ChangingPath()).equals(table)
    ''')
    reads = [
        "pa.OSFile(source)", "pa.memory_map(path=source)", "pa.input_stream(source=source)",
        "pq.read_table(outside / 'input.parquet')", "pq.ParquetFile(outside / 'input.parquet')",
        "pq.ParquetDataset(path_or_paths=[str(OUTPUT_DIR / 'file.parquet'), str(outside / 'input.parquet')])",
        "pq.read_metadata(outside / 'input.parquet')", "pq.read_schema(outside / 'input.parquet')",
        "ds.dataset(source=[str(OUTPUT_DIR / 'file.parquet'), str(outside / 'input.parquet')], format='parquet')",
        "csv.read_csv(input_file=source)", "csv.open_csv(source)", "arrow_json.read_json(outside / 'input.json')",
        "feather.FeatherDataset([str(outside / 'input.feather')]).read_table()",
        "feather.read_table(outside / 'input.feather')", "feather.read_feather(outside / 'input.feather')",
        "feather_set.read_table()",
        "orc.ORCFile(outside / 'input.orc')", "orc.read_table(outside / 'input.orc')",
        "ipc.open_file(str(outside / 'input.arrow'))", "ipc.open_stream(str(outside / 'input.stream'))",
        "local.open_input_file(source)", "local.get_file_info([str(OUTPUT_DIR), source])",
        "local.get_file_info(fs.FileSelector(str(outside)))",
        "ds.dataset(OUTPUT_DIR / 'dataset', format='parquet').filesystem.open_input_file(source)",
    ]
    writes = [
        "pa.OSFile(destination, 'w')", "pa.create_memory_map(path=destination, size=4)",
        "pa.memory_map(str(DATA_DIR / 'readonly'), 'r+')", "pa.output_stream(source=destination)",
        "pq.write_table(table, where=destination)", "pq.write_to_dataset(table, root_path=destination)",
        "ds.write_dataset(table, base_dir=destination, format='parquet')",
        "csv.write_csv(table, output_file=destination)", "csv.CSVWriter(sink=destination, schema=table.schema)",
        "feather.write_feather(table, dest=destination)", "orc.ORCWriter(where=destination)",
        "orc.write_table(table, where=destination)", "ipc.new_file(sink=destination, schema=table.schema)",
        "ipc.new_stream(destination, table.schema)", "local.open_append_stream(destination)",
        "local.copy_file(str(OUTPUT_DIR / 'local'), destination)",
    ]
    blocked = [
        "fs.S3FileSystem()", "fs.GcsFileSystem()", "fs.HadoopFileSystem()", "fs.AzureFileSystem()",
        "fs.SubTreeFileSystem(str(OUTPUT_DIR), local)", "fs.PyFileSystem(None)", "fs.FSSpecHandler(None)",
        "fs.resolve_s3_region('invalid-bucket')", "fs.copy_files(source, destination)",
        "fs.FileSystem.from_uri((outside / 'input.csv').as_uri())",
    ]
    (data_dir / "readonly").write_bytes(b"data")
    _check_runtime_denials(data_dir, tmp_path, setup, [
        *((expression, "read outside") for expression in reads),
        *((expression, "write outside OUTPUT_DIR") for expression in writes),
        *((expression, "guarded local Arrow filesystem") for expression in blocked),
        ("ds.dataset(source=13, format='parquet')", "file descriptors are disabled"),
        ("ds.dataset(source=object(), format='parquet')", "unsupported sandbox I/O target"),
    ])
    assert not (data_dir / "out").exists()


def test_path_open_and_audit_guards(data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "ALLOWED_MODULES", sandbox.ALLOWED_MODULES | {"os", "sys"})
    (data_dir / "input").write_text("input", encoding="utf-8")
    (tmp_path / "external").write_text("external", encoding="utf-8")
    methods = ("exists", "stat", "lstat", "is_file", "is_dir", "is_symlink", "is_mount", "is_junction",
               "resolve", "absolute", "readlink", "owner", "group")
    probes = [(f"outside.{name}()", "read outside") for name in methods if hasattr(Path, name)]
    if hasattr(Path, "copy"):
        probes.extend([("source.copy(DATA_DIR / 'copy')", "write outside OUTPUT_DIR"),
                       ("source.copy_into(DATA_DIR)", "write outside OUTPUT_DIR")])
    _check_runtime_denials(data_dir, tmp_path, '''\
        import os
        import sys
        from pathlib import Path
        source = DATA_DIR / 'input'
        outside = OUTPUT_DIR.parent / 'external'
        with open(source, 'r', -1, 'utf-8', None, None, True, None) as stream:
            assert stream.read() == 'input'
    ''', [
        *probes,
        ("source.samefile(outside)", "read outside"),
        ("Path.home()", "home directory access"),
        ("Path('~').expanduser()", "home directory access"),
        *((f"open({path!r})", "network paths") for path in (
            "//localhost/share", r"\\localhost\share", r"/\localhost\share", r"\/localhost/share",
            r"\\?\C:\sandbox", r"\\.\NUL", "//?/C:/sandbox", "//./NUL",
        )),
        ("open('name\\x00')", "NUL bytes"),
        ("open(str(source) + ':stream')", "alternate data streams"),
        ("open(source, 'r', -1, 'utf-8', None, None, True, lambda p, f: os.open(p, f))", "custom file openers"),
        ("open(source, closefd=False)", "closefd=False"),
        ("sys.audit('open', str(source), 'w', os.O_RDONLY)", "write outside OUTPUT_DIR"),
        ("sys.audit('open', str(source), 'r', os.O_CREAT | os.O_RDONLY)", "write outside OUTPUT_DIR"),
        ("sys.audit('open', 1, 'r', 0)", "file descriptors are disabled"),
    ])


def test_excel_and_hdf_guards(data_dir: Path, tmp_path: Path) -> None:
    pytest.importorskip("openpyxl")
    pd.DataFrame({"x": [1]}).to_excel(data_dir / "input.xlsx", index=False, engine="openpyxl")
    _check_runtime_denials(data_dir, tmp_path, '''\
        import pandas as pd
        with pd.ExcelFile(path_or_buffer=DATA_DIR / 'input.xlsx') as book:
            frame = book.parse()
        with pd.ExcelWriter(path=OUTPUT_DIR / 'copy.xlsx', engine='openpyxl') as writer:
            frame.to_excel(excel_writer=writer, index=False)
        assert pd.read_excel(OUTPUT_DIR / 'copy.xlsx')['x'].tolist() == [1]
    ''', [
        ("pd.ExcelFile(path_or_buffer=OUTPUT_DIR.parent / 'external.xlsx')", "read outside"),
        ("pd.ExcelWriter(path=DATA_DIR / 'write.xlsx', engine='openpyxl')", "write outside OUTPUT_DIR"),
        ("pd.HDFStore(OUTPUT_DIR / 'test.h5')", "HDFStore is disabled"),
        ("pd.read_csv(filepath_or_buffer=object())", "unsupported sandbox I/O target"),
    ])


def test_duckdb_config_allowlist(data_dir: Path, tmp_path: Path) -> None:
    _check_runtime_denials(data_dir, tmp_path, '''\
        import duckdb
        with duckdb.connect(config={'THREADS': 2, 'max_memory': '128 MB'}) as connection:
            assert connection.sql("SELECT current_setting('threads')").fetchone() == (2,)
    ''', [
        (f"duckdb.connect(config={config!r})", next(iter(config))) for config in (
            {"enable_external_access": True}, {"autoload_known_extensions": True}, {"default_order": "DESC"},
            {"threads": 0}, {"threads": 9}, {"threads": True}, {"threads": "2"}, {"memory_limit": 128},
            {"max_memory": False},
        )
    ])


def test_matplotlib_backend_is_locked(data_dir: Path, tmp_path: Path) -> None:
    _check_runtime_denials(data_dir, tmp_path, '''\
        import matplotlib
        import matplotlib.pyplot as plt
        matplotlib.use('aGg')
        plt.switch_backend('AGG')
        matplotlib.rcParams['backend'] = 'agg'
        assert matplotlib.get_backend().lower() == 'agg'

        def assign_backend():
            matplotlib.rcParams['backend'] = 'svg'

        def merge_backend():
            matplotlib.rcParams |= {'backend': 'svg'}
    ''', [
        ("matplotlib.use('svg')", "only the Agg matplotlib backend"),
        ("plt.switch_backend('svg')", "only the Agg matplotlib backend"),
        ("assign_backend()", "only the Agg matplotlib backend"),
        ("merge_backend()", "only the Agg matplotlib backend"),
        ("matplotlib.rcParams.update({'backend': 'svg'})", "only the Agg matplotlib backend"),
    ])


@pytest.mark.skipif(os.name != "nt", reason="the AppContainer boundary is Windows-only")
def test_appcontainer_is_an_os_boundary_without_any_python_guard(data_dir: Path, tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """A plain interpreter with none of the sandbox's Python guards, started in the AppContainer: Windows itself
    refuses the network (loopback included), child processes, and every file the run was not granted, including
    the folders of another run still in progress. Each run has its own profile, deleted with its grants afterwards."""
    import shutil
    import socket
    import threading

    (data_dir / "inside.txt").write_text("inside", encoding="utf-8")
    secret = tmp_path / "outside" / "secret.txt"
    secret.parent.mkdir()
    secret.write_text("TOP-SECRET", encoding="utf-8")
    probe = tmp_path / "probe.py"
    probe.write_text(dedent('''\
        import json, os, socket, subprocess, sys
        results = {}

        def attempt(name, action):
            try:
                results[name] = action()
            except Exception as exc:
                results[name] = "refused: " + type(exc).__name__

        attempt("read_data", lambda: open(os.path.join(os.environ["DATA_DIR"], "inside.txt")).read())
        attempt("write_output", lambda: open(os.path.join(os.environ["OUTPUT_DIR"], "ok.txt"), "w").write("ok"))
        attempt("read_outside", lambda: open(sys.argv[1]).read())
        attempt("list_home", lambda: len(os.listdir(sys.argv[2])))
        attempt("write_data", lambda: open(os.path.join(os.environ["DATA_DIR"], "x.txt"), "w").write("x"))
        attempt("other_run", lambda: open(sys.argv[4]).read())
        attempt("network", lambda: socket.create_connection(("1.1.1.1", 443), timeout=5).close())
        attempt("dns", lambda: socket.getaddrinfo("example.com", 443))
        attempt("loopback", lambda: socket.create_connection(("127.0.0.1", int(sys.argv[3])), timeout=5).close())
        attempt("child_process", lambda: subprocess.run([sys.executable, "-I", "-c", "pass"], timeout=20).returncode)
        print(json.dumps(results))
    '''), encoding="utf-8")

    # another run in progress: its own profile, granted its own folder
    other_name, other_sid, other_text = sandbox._create_profile()
    other_dir = tmp_path / "other_run"
    other_dir.mkdir()
    (other_dir / "values.json").write_text("{}", encoding="utf-8")
    sandbox._icacls(other_dir, "/grant", f"*{other_text}:(OI)(CI)(RX)", "/Q")
    profiles = []
    create = sandbox._create_profile
    monkeypatch.setattr(sandbox, "_create_profile", lambda: profiles.append(create()) or profiles[-1])
    listener = socket.create_server(("127.0.0.1", 0))
    def accept():
        try:
            listener.accept()
        except OSError:
            pass

    threading.Thread(target=accept, daemon=True).start()
    try:
        for run in (1, 2):
            output = tmp_path / f"output{run}"
            output.mkdir()
            shutil.copyfile(probe, output / "probe.py")         # the container can read only its own folders
            env = sandbox._environment(data_dir, output, None)
            if sys.prefix != sys.base_prefix:
                env["__PYVENV_LAUNCHER__"] = sys.executable
            log = tmp_path / f"probe{run}.txt"
            with log.open("w+b") as stream:
                returncode = sandbox._run_in_appcontainer(
                    [sys._base_executable, "-I", str(output / "probe.py"), str(secret), str(Path.home()),
                     str(listener.getsockname()[1]), str(other_dir / "values.json")],
                    timeout=90, env=env, cwd=output, stdout=stream, stderr=subprocess.STDOUT,
                    executable=sys._base_executable)
            contents = log.read_text(encoding="utf-8", errors="replace")
            assert returncode == 0, contents
            results = json.loads(contents.strip().splitlines()[-1])
            assert results["read_data"] == "inside" and results["write_output"] == 2
            for name in ("read_outside", "list_home", "write_data", "other_run", "network", "dns", "loopback",
                         "child_process"):
                assert str(results[name]).startswith("refused"), (name, results)
    finally:
        listener.close()
        sandbox._icacls(other_dir, "/remove:g", f"*{other_text}", "/Q")
        sandbox._delete_profile(other_name)
        sandbox._win32()[3].FreeSid(other_sid)

    (first, _, first_text), (second, _, second_text) = profiles
    assert first != second and first_text != second_text                    # no two runs share a SID
    packages = Path(os.environ["LOCALAPPDATA"]) / "Packages"
    assert not (packages / first).exists() and not (packages / second).exists()   # storage deleted with the run
    for text in (first_text, second_text):
        assert text not in sandbox._icacls(data_dir) and text not in sandbox._icacls(tmp_path / "output1")


@pytest.mark.skipif(os.name != "nt", reason="the AppContainer boundary is Windows-only")
def test_the_python_installation_is_read_through_a_capability_not_per_run_grants() -> None:
    capability, text = sandbox._runtime_capability_sid()
    assert text.startswith("S-1-15-3-1024-")                    # a custom capability: Windows gives it no rights
    for root in (sys.base_prefix, sys.prefix):
        assert sandbox._readable_by(root, ("AC", text))
    assert not sandbox._readable_by(str(Path.home()), ("AC", text))


def test_the_cache_folder_may_not_overlap_the_data_or_output_folder(data_dir: Path, tmp_path: Path) -> None:
    output = tmp_path / "output"
    for cache in (data_dir, data_dir / "fonts", tmp_path):          # equal to, inside, or around them
        result = sandbox.execute("save_values({'x': 1})", data_dir, output, cache_dir=cache)
        assert not result.success and "cache directory" in result.error, cache
    assert sandbox.execute("save_values({'x': 1})", data_dir, output, cache_dir=tmp_path / "mpl").success


@pytest.mark.skipif(os.name == "nt", reason="the address-space cap and its thread pins apply outside Windows")
def test_outside_windows_the_memory_cap_does_not_depend_on_the_number_of_cores(tmp_path: Path) -> None:
    """RLIMIT_AS counts reserved address space. Allocator arenas and BLAS buffers reserve it per core, so the sandbox
    pins them; DuckDB gets at most 8 threads. Without this, DuckDB failed to allocate under the cap on 12 cores."""
    data, out = tmp_path / "data", tmp_path / "out"
    data.mkdir()
    out.mkdir()
    env = sandbox._environment(data, out, None)
    pins = {key: env[key] for key in ("MALLOC_ARENA_MAX", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")}
    assert pins == {"MALLOC_ARENA_MAX": "2", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    code = dedent("""
        import duckdb
        save_values({'threads': int(duckdb.sql("SELECT current_setting('threads')").fetchone()[0])})
    """)
    result = sandbox.execute(code, data, tmp_path / "run", cache_dir=tmp_path / "mpl")
    assert result.success, result.error or result.stderr
    assert 1 <= result.computed_values["threads"] <= 8
    # the cap still stops a runaway script: 6 GiB at once is more than the 5 GiB of address space
    runaway = sandbox.execute("block = bytearray(6 * 1024**3)\nsave_values({'x': 1})", data, tmp_path / "runaway",
                              cache_dir=tmp_path / "mpl")
    assert not runaway.success and "MemoryError" in runaway.stderr


def test_sandbox_isolation_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANALYST_SANDBOX_ISOLATION", raising=False)
    monkeypatch.setattr(sandbox, "_system", lambda: "windows")
    assert sandbox.isolation() == "appcontainer"
    monkeypatch.setenv("ANALYST_SANDBOX_ISOLATION", " Job ")
    assert sandbox.isolation() == "job"
    monkeypatch.setenv("ANALYST_SANDBOX_ISOLATION", "none")
    with pytest.raises(ValueError):
        sandbox.isolation()

    monkeypatch.setattr(sandbox, "_system", lambda: "linux")      # the kernel filter, unless the operator says otherwise
    monkeypatch.delenv("ANALYST_SANDBOX_ISOLATION")
    assert sandbox.isolation() == "seccomp"
    monkeypatch.setenv("ANALYST_SANDBOX_ISOLATION", " External ")
    assert sandbox.isolation() == "external"
    monkeypatch.setenv("ANALYST_SANDBOX_ISOLATION", "appcontainer")
    with pytest.raises(ValueError, match="'seccomp' or 'external'"):
        sandbox.isolation()

    monkeypatch.setattr(sandbox, "_system", lambda: "darwin")     # no OS boundary of our own: say so
    monkeypatch.delenv("ANALYST_SANDBOX_ISOLATION")
    with pytest.raises(OSError, match="ANALYST_SANDBOX_ISOLATION=external"):
        sandbox.isolation()
    monkeypatch.setenv("ANALYST_SANDBOX_ISOLATION", "external")
    assert sandbox.isolation() == "external"


ALLOW, KILL, EPERM, ENOSYS = 0x7FFF0000, 0x80000000, 0x00050001, 0x00050026


def _decide(program, number, arch, *args):
    """What the kernel does with one system call under a classic-BPF seccomp program (the subset the filter uses)."""
    data = number.to_bytes(4, "little") + arch.to_bytes(4, "little") + bytes(8) + b"".join(
        (value % 2**64).to_bytes(8, "little") for value in (*args, *[0] * (6 - len(args))))
    accumulator = counter = 0
    while True:
        code, jump_true, jump_false, k = program[counter]
        if code == 0x20:
            accumulator = int.from_bytes(data[k:k + 4], "little")
            counter += 1
        elif code in (0x15, 0x35, 0x45):
            taken = {0x15: accumulator == k, 0x35: accumulator >= k, 0x45: bool(accumulator & k)}[code]
            counter += 1 + (jump_true if taken else jump_false)
        else:
            assert code == 0x06
            return k


@pytest.mark.parametrize("machine, arch, calls", [
    ("x86_64", 0xC000003E, dict(read=0, socket=41, socketpair=53, clone=56, fork=57, vfork=58, execve=59, kill=62,
                                ptrace=101, tgkill=234, prlimit64=302, process_vm_readv=310, bpf=321)),
    ("aarch64", 0xC00000B7, dict(read=63, socket=198, socketpair=199, clone=220, fork=None, vfork=None, execve=221,
                                 kill=129, ptrace=117, tgkill=131, prlimit64=261, process_vm_readv=270, bpf=280)),
])
def test_the_linux_kernel_filter_program(machine: str, arch: int, calls: dict) -> None:
    pid = 4242
    program = sandbox._seccomp_program(machine, pid)
    assert len(program) < 4096 and all(0 <= jt < 256 and 0 <= jf < 256 for _, jt, jf, _ in program)

    def decide(name_or_number, *args, abi=arch):
        number = calls[name_or_number] if isinstance(name_or_number, str) else name_or_number
        return _decide(program, number, abi, *args)

    assert decide("read", 0) == ALLOW
    af_unix, af_inet, af_inet6, af_packet, af_netlink, af_vsock = 1, 2, 10, 17, 16, 40
    assert decide("socket", af_unix, 1) == ALLOW and decide("socketpair", af_unix, 1) == ALLOW
    for family in (af_inet, af_inet6, af_packet, af_netlink, af_vsock):
        assert decide("socket", family, 1) == EPERM and decide("socketpair", family, 1) == EPERM
    thread = 0x3D0F00                                  # what glibc's pthread_create passes
    assert decide("clone", thread) == ALLOW
    for flags in (17, 0x4111, 0x1200011):              # fork(), posix_spawn's CLONE_VM | CLONE_VFORK, glibc fork
        assert decide("clone", flags) == EPERM
    assert decide(435) == ENOSYS                       # clone3: the C library falls back to clone
    for name in ("execve", "ptrace", "process_vm_readv", "bpf") + (("fork", "vfork") if calls["fork"] else ()):
        assert decide(name) == EPERM, name
    for number in (425, 426, 427, 434, 438):           # io_uring, pidfd_open, pidfd_getfd
        assert decide(number) == EPERM
    for name in ("kill", "tgkill", "prlimit64"):       # only the run itself
        assert decide(name, pid) == ALLOW and decide(name, 0) == ALLOW
        assert decide(name, 1) == EPERM and decide(name, pid + 1) == EPERM and decide(name, -1) == EPERM
    assert decide("read", abi=0x40000003) == KILL      # 32-bit system calls
    if machine == "x86_64":
        assert decide(0x40000000 + 41, af_inet) == KILL     # x32 system calls

    with pytest.raises(OSError, match="ANALYST_SANDBOX_ISOLATION=external"):
        sandbox._seccomp_program("riscv64", pid)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the seccomp filter is Linux-only")
def test_the_linux_kernel_filter_holds_past_the_python_guards(tmp_path: Path) -> None:
    """What a script that got past the static check and the Python guards could still do, with and without the
    filter. The app's own process is the probe's parent, as for a real run."""
    sandbox._protect_server()
    probe = dedent("""
        import ctypes, errno, json, os, resource, socket, threading
        results = {}
        def attempt(name, action):
            try:
                action()
                results[name] = "allowed"
            except OSError as exc:
                results[name] = errno.errorcode.get(exc.errno, str(exc.errno))
        libc = ctypes.CDLL(None, use_errno=True)
        def system_call(number, *args):
            if libc.syscall(number, *args) == -1:
                raise OSError(ctypes.get_errno(), "")
        if FILTER:
            _install_kernel_filter()
        attempt("inet", lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM).close())
        attempt("inet6", lambda: socket.socket(socket.AF_INET6, socket.SOCK_DGRAM).close())
        attempt("netlink", lambda: socket.socket(socket.AF_NETLINK, socket.SOCK_RAW).close())
        attempt("unix", lambda: socket.socket(socket.AF_UNIX).close())
        attempt("fork", lambda: os._exit(0) if os.fork() == 0 else os.wait())
        attempt("parent environ", lambda: open(f"/proc/{os.getppid()}/environ", "rb").read())
        attempt("parent memory", lambda: open(f"/proc/{os.getppid()}/mem", "rb").close())
        attempt("signal the parent", lambda: os.kill(os.getppid(), 0))
        attempt("signal itself", lambda: os.kill(os.getpid(), 0))
        attempt("parent limits", lambda: resource.prlimit(os.getppid(), resource.RLIMIT_NOFILE))
        attempt("own limits", lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)))
        attempt("io_uring", lambda: system_call(425, 1, ctypes.create_string_buffer(120)))
        attempt("clone3", lambda: system_call(435, 0, 0))
        worker = threading.Thread(target=lambda: results.__setitem__("thread", "ran"))
        worker.start()
        worker.join()
        if FILTER:                                     # without it, the probe would become /bin/true
            attempt("exec", lambda: os.execv("/bin/true", ["true"]))
        print(json.dumps(results))
    """)
    kernel_filter = "\n\n".join(dedent(inspect.getsource(part))
                                 for part in (sandbox._seccomp_program, sandbox._install_kernel_filter))

    def run(with_filter: bool) -> dict[str, str]:
        source = kernel_filter + f"\n\nFILTER = {with_filter}\n" + probe
        done = subprocess.run([sys.executable, "-I", "-c", source], capture_output=True, text=True, timeout=60,
                              env={"PATH": "/usr/bin:/bin"})
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)

    filtered = run(True)
    assert filtered == {
        "inet": "EPERM", "inet6": "EPERM", "netlink": "EPERM", "unix": "allowed", "fork": "EPERM",
        "parent environ": "EACCES", "parent memory": "EACCES", "signal the parent": "EPERM",
        "signal itself": "allowed", "parent limits": "EPERM", "own limits": "allowed", "io_uring": "EPERM",
        "clone3": "ENOSYS", "thread": "ran", "exec": "EPERM",
    }
    unfiltered = run(False)                            # the same probe without the filter: the checks above mean something
    assert unfiltered["inet"] == unfiltered["fork"] == unfiltered["signal the parent"] == "allowed"
    assert unfiltered["parent environ"] == "EACCES"    # the app's process is non-dumpable either way


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the seccomp filter is Linux-only")
def test_a_linux_run_installs_the_kernel_filter_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.delenv("ANALYST_SANDBOX_ISOLATION", raising=False)
    filtered = sandbox.execute("save_values({'x': 1})", data, tmp_path / "filtered", cache_dir=tmp_path / "mpl")
    assert filtered.success, filtered.error or filtered.stderr
    runner = (tmp_path / "filtered" / "_runner.py").read_text(encoding="utf-8")
    assert runner.index("\n_install_kernel_filter()\n") < runner.index("def _run_analysis(")
    monkeypatch.setenv("ANALYST_SANDBOX_ISOLATION", "external")   # the operator's own boundary: no filter of ours
    external = sandbox.execute("save_values({'x': 1})", data, tmp_path / "external", cache_dir=tmp_path / "mpl")
    assert external.success and "_install_kernel_filter" not in (tmp_path / "external" / "_runner.py").read_text()


@pytest.mark.skipif(os.name != "nt", reason="requires Windows Job Objects")
def test_windows_job_prevents_child_process(tmp_path: Path) -> None:
    command = [sys._base_executable, "-I", "-c",
               "import subprocess; print('probe started', flush=True); "
               "subprocess.run(['cmd', '/c', 'echo grandchild ran'], check=True)"]
    log = tmp_path / "job.txt"
    with log.open("wb") as stream:
        returncode = sandbox._run_in_windows_job(command, timeout=10, stdout=stream, stderr=subprocess.STDOUT,
                                                  stdin=subprocess.DEVNULL)
    contents = log.read_bytes().decode("utf-8", errors="replace")   # the OS message is in the console code page
    assert returncode != 0
    assert "probe started" in contents and "WinError 1816" in contents
    assert "grandchild ran" not in contents.splitlines()


def test_large_stdout_keeps_only_tail_in_result(data_dir: Path, tmp_path: Path) -> None:
    output = tmp_path / "output"
    code = "print('x' * (50 * 1024**2) + '🙂' * 4000 + 'END'); save_values({'ok': True})"
    result = sandbox.execute(code, data_dir, output)
    assert result.success, result.stderr or result.error
    assert result.stdout == "x" * 3996 + "🙂" * 4000 + "END\n"
    assert (output / "stdout.txt").stat().st_size >= 50 * 1024**2
    assert (output / "stderr.txt").stat().st_size == 0


@pytest.mark.parametrize(("code", "message"), [
    ("print('no results')", "computed_values.json missing"),
    ("save_values({})", "computed_values.json is empty"),
    ("(OUTPUT_DIR / 'computed_values.json').write_text('[]')", "computed_values.json is not a JSON object"),
    ("(OUTPUT_DIR / 'computed_values.json').write_text('{bad}')", "computed_values.json is not valid JSON"),
    ("pass\nraise ValueError('test failure')", "exit code 1: ValueError: test failure"),
    ("save_values({'big': 'x' * 1024**2})", "exceeds the 1 MB size limit"),
    ("save_values({'big_list': [1] * 1001})", "'big_list' exceeds the 1000-item list limit"),
    ("save_values({'nested': [[1]]})", "'nested' must contain only JSON scalars"),
    ("(OUTPUT_DIR / 'computed_values.json').write_text('{\"object\": {\"x\": 1}}')", "'object' must be a JSON scalar"),
    ("save_values({'_units': {'x': 1}})", "'_units' must be an object mapping strings to strings"),
    ("save_values({'_sources': ['document', 1]})", "'_sources' must be a list of strings"),
    ("save_values({'_sources': 'document'})", "'_sources' must be a list of strings"),
    ("(OUTPUT_DIR / 'computed_values.json').write_text('{\"x\": 1e1000}')", "with finite numbers"),
])
def test_output_errors(code: str, message: str, data_dir: Path, tmp_path: Path) -> None:
    result = sandbox.execute(code, data_dir, tmp_path / "output")
    assert not result.success
    assert result.error and message in result.error
    if message.startswith("exit code"):
        assert 'File "analysis.py", line 2' in result.stderr


def test_output_directory_must_be_empty(data_dir: Path, tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.mkdir()
    (output / "computed_values.json").write_text('{"stale": true}', encoding="utf-8")
    result = sandbox.execute("save_values({'fresh': True})", data_dir, output)
    assert not result.success and result.error == "OUTPUT_DIR must be empty"
    assert result.computed_values == {}
    assert not (output / "analysis.py").exists()


@pytest.mark.parametrize("schema", [InvestigationPlan, DocExtractionResult, VerifierOutput])
def test_model_schemas_require_all_properties(schema) -> None:
    def check(node: object) -> None:
        if isinstance(node, dict):
            assert "default" not in node
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False
                assert set(node.get("required", [])) == set(node.get("properties", {}))
            for value in node.values():
                check(value)
        elif isinstance(node, list):
            for value in node:
                check(value)

    check(schema.model_json_schema())
