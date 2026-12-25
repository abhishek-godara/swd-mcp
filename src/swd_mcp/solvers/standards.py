"""Clean-room DuckDB engineering standards store (ISO 273, DIN 338, alloys)."""

from pathlib import Path
import threading
from typing import Literal

import duckdb
from pydantic import BaseModel


class AlloySpec(BaseModel):
    """Engineering alloy / polymer properties for solver and DFM checks."""

    name: str
    category: Literal["metal", "plastic"]
    yield_mpa: float
    uts_mpa: float
    modulus_gpa: float
    density_g_cm3: float
    cte_um_m_k: float
    min_cnc_wall_mm: float
    anodizable: bool


class StandardsStore:
    """Embedded DuckDB lookup store for metric fasteners, drills, and materials."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = str(db_path)
        self.conn = duckdb.connect(database=self._db_path)
        self._seed()

    def close(self) -> None:
        """Close the underlying DuckDB connection."""
        self.conn.close()

    def _seed(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS iso273 (
                nominal_mm DOUBLE PRIMARY KEY,
                fine_mm DOUBLE,
                medium_mm DOUBLE,
                coarse_mm DOUBLE
            );
            DELETE FROM iso273;
            INSERT INTO iso273 VALUES
                (3.0, 3.2, 3.4, 3.6),
                (3.5, 3.7, 3.9, 4.2),
                (4.0, 4.3, 4.5, 4.8),
                (5.0, 5.3, 5.5, 5.8),
                (6.0, 6.4, 6.6, 7.0),
                (8.0, 8.4, 9.0, 10.0),
                (10.0, 10.5, 11.0, 12.0),
                (12.0, 13.0, 13.5, 14.5),
                (14.0, 15.0, 15.5, 16.5),
                (16.0, 17.0, 17.5, 18.5);
            """
        )

        # DIN 338 jobber HSS metric drills: 0.1 mm steps (1.0..10.0), 0.5 mm steps (10.5..16.0)
        drill_sizes = [round(1.0 + 0.1 * i, 1) for i in range(91)] + [
            round(10.5 + 0.5 * i, 1) for i in range(12)
        ]
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS din338_drills (
                diameter_mm DOUBLE PRIMARY KEY,
                flute_length_mm DOUBLE,
                overall_length_mm DOUBLE
            );
            DELETE FROM din338_drills;
            """
        )
        self.conn.executemany(
            "INSERT INTO din338_drills VALUES (?, ?, ?)",
            [
                (d, round(d * 6.5 + 12.0, 1), round(d * 9.0 + 24.0, 1))
                for d in drill_sizes
            ],
        )

        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS alloys (
                name VARCHAR PRIMARY KEY,
                category VARCHAR,
                yield_mpa DOUBLE,
                uts_mpa DOUBLE,
                modulus_gpa DOUBLE,
                density_g_cm3 DOUBLE,
                cte_um_m_k DOUBLE,
                min_cnc_wall_mm DOUBLE,
                anodizable BOOLEAN
            );
            DELETE FROM alloys;
            INSERT INTO alloys VALUES
                ('6061-T6', 'metal', 276.0, 310.0, 68.9, 2.70, 23.6, 0.79, TRUE),
                ('7075-T6', 'metal', 503.0, 572.0, 71.7, 2.81, 23.4, 0.79, TRUE),
                ('2024-T3', 'metal', 345.0, 483.0, 73.1, 2.78, 22.9, 0.79, TRUE),
                ('304_SS', 'metal', 215.0, 505.0, 193.0, 8.00, 17.3, 0.79, FALSE),
                ('316L_SS', 'metal', 170.0, 485.0, 193.0, 8.00, 16.0, 0.79, FALSE),
                ('1018_STEEL', 'metal', 370.0, 440.0, 205.0, 7.87, 11.5, 0.79, FALSE),
                ('4140_STEEL', 'metal', 655.0, 950.0, 210.0, 7.85, 12.3, 0.79, FALSE),
                ('TI_6AL_4V', 'metal', 880.0, 950.0, 113.8, 4.43, 8.6, 0.79, FALSE),
                ('C36000_BRASS', 'metal', 310.0, 400.0, 97.0, 8.50, 20.5, 0.79, FALSE),
                ('DELRIN_POM', 'plastic', 69.0, 70.0, 3.1, 1.41, 122.0, 1.50, FALSE);
            """
        )

    def get_iso273_clearance(
        self,
        nominal_diameter_mm: float,
        series: Literal["fine", "medium", "coarse"] = "medium",
    ) -> float | None:
        """Look up ISO 273 clearance hole diameter in mm for M3-M16."""
        if series not in ("fine", "medium", "coarse"):
            raise ValueError(f"Invalid ISO 273 series: {series}")
        col = f"{series}_mm"
        row = self.conn.execute(
            f"SELECT {col} FROM iso273 WHERE nominal_mm = ?",
            [nominal_diameter_mm],
        ).fetchone()
        return float(row[0]) if row is not None else None

    def list_din338_drills(self) -> list[float]:
        """Return all standard DIN 338 metric drill diameters in mm."""
        rows = self.conn.execute(
            "SELECT diameter_mm FROM din338_drills ORDER BY diameter_mm"
        ).fetchall()
        return [float(r[0]) for r in rows]

    def snap_din338_drill(
        self,
        target_mm: float,
        mode: Literal["nearest", "ceil", "floor"] = "nearest",
    ) -> float:
        """Snap an arbitrary hole diameter to the closest standard DIN 338 drill."""
        if mode == "ceil":
            row = self.conn.execute(
                "SELECT diameter_mm FROM din338_drills WHERE diameter_mm >= ? ORDER BY diameter_mm ASC LIMIT 1",
                [target_mm],
            ).fetchone()
            if row is not None:
                return float(row[0])
        elif mode == "floor":
            row = self.conn.execute(
                "SELECT diameter_mm FROM din338_drills WHERE diameter_mm <= ? ORDER BY diameter_mm DESC LIMIT 1",
                [target_mm],
            ).fetchone()
            if row is not None:
                return float(row[0])

        row = self.conn.execute(
            "SELECT diameter_mm FROM din338_drills ORDER BY ABS(diameter_mm - ?), diameter_mm ASC LIMIT 1",
            [target_mm],
        ).fetchone()
        if row is None:
            raise RuntimeError("din338_drills table is empty")
        return float(row[0])

    def get_alloy(self, name: str) -> AlloySpec | None:
        """Fetch engineering alloy specification by name (case-insensitive)."""
        row = self.conn.execute(
            """
            SELECT name, category, yield_mpa, uts_mpa, modulus_gpa,
                   density_g_cm3, cte_um_m_k, min_cnc_wall_mm, anodizable
            FROM alloys
            WHERE UPPER(name) = UPPER(?)
            """,
            [name],
        ).fetchone()
        if row is None:
            return None
        return AlloySpec(
            name=row[0],
            category=row[1],
            yield_mpa=float(row[2]),
            uts_mpa=float(row[3]),
            modulus_gpa=float(row[4]),
            density_g_cm3=float(row[5]),
            cte_um_m_k=float(row[6]),
            min_cnc_wall_mm=float(row[7]),
            anodizable=bool(row[8]),
        )

    def list_alloys(self) -> list[AlloySpec]:
        """Return all seeded engineering alloys ordered by name."""
        rows = self.conn.execute(
            """
            SELECT name, category, yield_mpa, uts_mpa, modulus_gpa,
                   density_g_cm3, cte_um_m_k, min_cnc_wall_mm, anodizable
            FROM alloys
            ORDER BY name
            """
        ).fetchall()
        return [
            AlloySpec(
                name=r[0],
                category=r[1],
                yield_mpa=float(r[2]),
                uts_mpa=float(r[3]),
                modulus_gpa=float(r[4]),
                density_g_cm3=float(r[5]),
                cte_um_m_k=float(r[6]),
                min_cnc_wall_mm=float(r[7]),
                anodizable=bool(r[8]),
            )
            for r in rows
        ]


_SHARED_STORE_LOCK = threading.Lock()
_SHARED_STANDARDS_STORE: StandardsStore | None = None


def get_shared_standards_store() -> StandardsStore:
    """Return a cached thread-safe read-only in-memory StandardsStore singleton."""
    global _SHARED_STANDARDS_STORE
    if _SHARED_STANDARDS_STORE is None:
        with _SHARED_STORE_LOCK:
            if _SHARED_STANDARDS_STORE is None:
                _SHARED_STANDARDS_STORE = StandardsStore()
    return _SHARED_STANDARDS_STORE


def query_iso273_clearance(
    nominal_diameter_mm: float,
    series: Literal["fine", "medium", "coarse"] = "medium",
) -> float | None:
    """Convenience function querying ISO 273 metric clearance hole diameter in mm."""
    return get_shared_standards_store().get_iso273_clearance(nominal_diameter_mm, series=series)
