# python-graphs

Tool for generating program graph representations for machine-learning applications.
It combines syntax, control-flow, and **data-flow** relationships into a program graph.
The original repo is: https://github.com/google-research/python-graphs

## Usage
1. Install `pip install python_graphs`.
2. Add the DFD generator to the desired directory
3. Go to that directory and run `python dfd_gen.py`

## Implementation 
- It includes different modules, e.g., `data_flow` for computing data flow analyses.
- `COMPUTED_FROM` connects an assignment target to variable occurrences in its expression.
- `LAST_READ` connects an access to previous read accesses.
- `LAST_WRITE` connects an access to previous write accesses.
