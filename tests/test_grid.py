import lib.grid as grid


# Guarantee: expand_param_grid returns, for an empty dict, a list with only one empty dict.
def test_empty_params_returns_single_empty_dict():
    assert grid.expand_param_grid({}) == [{}]


# Guarantee: expand_param_grid does not expand a dict with only scalar values and returns a list with that one dict.
def test_scalar_values_are_wrapped_as_single_option():
    out = grid.expand_param_grid({"a": 1, "b": "x"})
    assert out == [{"a": 1, "b": "x"}]


# Guarantee: expand_param_grid returns the Cartesian product of list values as a list of dicts.
def test_cartesian_product_of_list_values():
    out = grid.expand_param_grid({"a": [1, 2], "b": [10, 20]})
    assert out == [
        {"a": 1, "b": 10},
        {"a": 1, "b": 20},
        {"a": 2, "b": 10},
        {"a": 2, "b": 20},
    ]


# Guarantee: expand_param_grid, when scalars and lists are mixed, keeps each scalar at the same value in every combination and expands only the list values.
def test_mixed_scalar_and_list_values():
    out = grid.expand_param_grid({"a": [1, 2], "b": "fixed"})
    assert out == [{"a": 1, "b": "fixed"}, {"a": 2, "b": "fixed"}]
