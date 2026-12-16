"""
The demo bug set for the course evaluation (PRD milestone 7).

Each snippet carries a canonical `check` used ONLY for scoring — it is run,
concatenated after the candidate fix, in the sandbox to decide pass/fail for
both the single-call baseline and the 3-agent pipeline, so the comparison is
fair. The pipeline's PM agent writes its own check at runtime; this canonical
check is the independent ground truth for the evaluation.

Each `check` is written to be self-contained (imports what it needs) and to
FAIL on the original buggy code.
"""

from dataclasses import dataclass


@dataclass
class DemoSnippet:
    name: str
    description: str
    code: str
    error: str
    expected_behavior: str
    check: str            # ground-truth driver, appended after the fix
    category: str


SNIPPETS: list[DemoSnippet] = [
    DemoSnippet(
        name="off_by_one",
        description="IndexError from range(len(lst)+1)",
        category="off-by-one",
        code=(
            "def total(lst):\n"
            "    s = 0\n"
            "    for i in range(len(lst) + 1):\n"
            "        s += lst[i]\n"
            "    return s\n"
        ),
        error="IndexError: list index out of range",
        expected_behavior="Return the sum of the list.",
        check="assert total([1, 2, 3]) == 6\nassert total([]) == 0\n",
    ),
    DemoSnippet(
        name="wrong_formula",
        description="Circle area uses 2*pi*r (circumference) instead of pi*r^2",
        category="wrong formula",
        code=(
            "import math\n"
            "def area(r):\n"
            "    return 2 * math.pi * r\n"
        ),
        error="(no exception) area(2) returns 12.566 but should be ~12.566?? wrong for r=3",
        expected_behavior="Return the area of a circle, pi * r**2.",
        check=(
            "import math\n"
            "assert abs(area(2) - math.pi * 4) < 1e-9\n"
            "assert abs(area(3) - math.pi * 9) < 1e-9\n"
        ),
    ),
    DemoSnippet(
        name="missing_import",
        description="Uses math.sqrt without importing math",
        category="missing import",
        code=(
            "def hyp(a, b):\n"
            "    return math.sqrt(a * a + b * b)\n"
        ),
        error="NameError: name 'math' is not defined",
        expected_behavior="Return the hypotenuse length.",
        check="assert abs(hyp(3, 4) - 5.0) < 1e-9\n",
    ),
    DemoSnippet(
        name="mutable_default_arg",
        description="Shared mutable default list accumulates across calls",
        category="mutable default arg",
        code=(
            "def collect(x, acc=[]):\n"
            "    acc.append(x)\n"
            "    return acc\n"
        ),
        error="(no exception) collect(1) then collect(2) returns [1, 2] not [2]",
        expected_behavior="Each call with no acc should start from an empty list.",
        check=(
            "assert collect(1) == [1]\n"
            "assert collect(2) == [2]\n"
        ),
    ),
    DemoSnippet(
        name="infinite_loop",
        description="while n > 0 never decrements n",
        category="infinite loop",
        code=(
            "def countdown(n):\n"
            "    while n > 0:\n"
            "        pass\n"
            "    return 'done'\n"
        ),
        error="(hangs) countdown(3) never returns",
        expected_behavior="Count down to zero and return 'done'.",
        check="assert countdown(3) == 'done'\n",
    ),
    DemoSnippet(
        name="missing_package",
        description="Uses numpy (not installed); correct fix uses stdlib statistics",
        category="missing package",
        code=(
            "import numpy as np\n"
            "def mean(xs):\n"
            "    return float(np.mean(xs))\n"
        ),
        error="ModuleNotFoundError: No module named 'numpy'",
        expected_behavior="Return the arithmetic mean of the list.",
        check="assert mean([2, 4, 6]) == 4.0\n",
    ),
]
