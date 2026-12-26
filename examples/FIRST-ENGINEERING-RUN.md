# First practical engineering run

Use this as a real evaluation of your installed local model.

Project name: Statistics toolkit

Brief: A pure-Python statistics module for my BTech and IIT Madras study work. No third-party dependencies. Tiny, testable source files.

Stack: Python

Goal to paste into Engineering Studio:
> Write a complete standard-library Python statistics module with safe mean and sample variance functions, rejecting empty input and variance with fewer than two numbers. Include unittest tests for a known dataset, one item, negative numbers, and invalid lengths. Add a short README. Use no third-party packages and ensure the test file imports the correct module.

Acceptance checks:
- Module and test file use matching imports and names.
- Mean of [1,2,3] is 2 and sample variance is 1.
- Empty mean and fewer than two points for sample variance raise ValueError.
- Unit test discovery runs at least one actual test and reports all test results.
- Review proposed file paths, code, tests and QA notes before applying.
- If tests fail, repair the responsible staged file and resume. Test again.
- Create a Git checkpoint only after approval.

Use small changes per run. A strong AI workflow is demonstrated by evidence, not by the size of the team or the confidence of a model response.
