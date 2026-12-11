import numpy as np
import pytest
from shapely.geometry import box

from twin.citygen.fetch.population import window_total


def test_a_window_on_whole_cells_sums_those_cells():
    grid = np.array([[10.0, 20.0, 30.0], [40.0, 50.0, 60.0]])
    total, cells = window_total(grid, (0.0, 200.0), 100.0, box(100, 100, 300, 200))   # the top row's last two cells
    assert total == pytest.approx(50.0) and cells == 2


def test_a_cell_cut_by_the_window_counts_for_its_share():
    grid = np.array([[100.0, 100.0]])
    total, cells = window_total(grid, (0.0, 100.0), 100.0, box(50, 0, 150, 100))     # half of each cell
    assert total == pytest.approx(100.0) and cells == 2


def test_cells_without_data_count_zero_and_a_window_outside_the_block_counts_nothing():
    grid = np.array([[-200.0, 40.0]])
    assert window_total(grid, (0.0, 100.0), 100.0, box(0, 0, 200, 100)) == (pytest.approx(40.0), 2)
    assert window_total(grid, (0.0, 100.0), 100.0, box(1000, 1000, 1100, 1100)) == (0.0, 0)
