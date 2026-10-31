"""Static descriptions of the finitely checked algorithm families.

Plain data, no executable logic. Descriptions are original wording; sources are
cited by name only. Each record names its implementation file and function, its
reference file and function, its mutants (mutant ``a-b`` is the function
``mutant_a_b`` in the implementation file) and its declared domain size, which
check() compares with what the pinned ``cases()`` enumerator produces.
"""

PURE = ('None. A pure, deterministic function of its arguments: inputs are immutable, '
        'all scratch state is local to one call, and the result is a fresh immutable value.')
INTEGERS = 'Exact Python integers; no floating point.'
COMPARISONS = 'Integer comparisons only; no arithmetic on the values.'
CHECK_LIMIT = ('Resource use is not part of the finite check, which bounds only input size; '
               'host limits (memory, recursion depth) are not domain refusals.')

FAMILIES = (
    {
        'id': 'heapsort',
        'title': 'Heapsort',
        'summary': ('Sorts a tuple of integers in place on a private copy by building a binary '
                    'max-heap from the bottom up and repeatedly moving the maximum to the end '
                    'of the shrinking heap.'),
        'syllabus': ('adm2-14.1',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'SortedSequence',
                             'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'values: a tuple of int.',
            'outputs': "('ok', t) where t is a tuple holding the same multiset as values in nondecreasing order.",
            'preconditions': ('values is a tuple whose elements are exactly of type int (bool is rejected).',),
            'postconditions': ('t is a permutation of values.', 't[i] <= t[i+1] for every adjacent pair.'),
            'failure': "('reject', 'invalid-input') when values is not a tuple of int.",
            'ties': 'Equal integers are indistinguishable, so their relative order is unobservable.',
            'arithmetic': COMPARISONS,
            'effects': PURE,
            'termination': 'Each sift-down moves strictly down the heap and the extraction loop runs len(values)-1 times.',
            'resources': 'O(n log n) comparisons and O(n) extra space for the private copy. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 21845 tuples of length 0..7 over {0,1,2,3}; all 5040 permutations '
                                   'of (0,...,6); five malformed inputs (a string, None, an int, a tuple '
                                   'containing True, a tuple containing None).'),
                   'case_count': 26890},
        'implementation': ('sources/heapsort.py', 'heapsort'),
        'reference': ('references/heapsort.py', 'reference',
                      "Python's built-in sorted(); shares no code with the heap operations."),
        'mutants': (
            ('left-child-only', 'Sift-down never compares with the right child.'),
            ('heapify-skips-last-parent', 'Heap construction starts one parent too late.'),
            ('extraction-stops-early', 'The extraction loop stops before placing position 1.'),
        ),
        'sources': ('J. W. J. Williams, Algorithm 232: Heapsort, Communications of the ACM 7(6), 1964.',
                    'R. W. Floyd, Algorithm 245: Treesort 3, Communications of the ACM 7(12), 1964.'),
    },
    {
        'id': 'insertion-sort-stable',
        'title': 'Stable insertion sort of keyed records',
        'summary': ('Sorts (key, payload) records by key with insertion sort, shifting only strictly '
                    'larger keys so that records with equal keys keep their input order; a '
                    'small-input baseline with an exact stability contract.'),
        'syllabus': ('adm2-14.1',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'SortedSequence', 'StableOrder',
                             'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'records: a tuple of (key, payload) pairs of int.',
            'outputs': "('ok', t) where t holds the records ordered by key, equal keys in input order.",
            'preconditions': ('records is a tuple of 2-tuples whose entries are exactly of type int.',),
            'postconditions': ('t is a permutation of records.',
                               't is nondecreasing by key.',
                               'Records with equal keys appear in t in the same relative order as in records.'),
            'failure': "('reject', 'invalid-input') for any malformed argument.",
            'ties': 'Equal keys keep input order (stability); payloads never influence the order.',
            'arithmetic': COMPARISONS,
            'effects': PURE,
            'termination': 'The inner loop index decreases strictly and stops at -1.',
            'resources': 'O(n^2) comparisons and moves in the worst case, O(n) extra space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 55987 tuples of 0..6 records with key in {0,1,2} and payload in '
                                   '{0,1}; five malformed inputs.'),
                   'case_count': 55992},
        'implementation': ('sources/insertion_sort.py', 'insertion_sort'),
        'reference': ('references/insertion_sort.py', 'reference',
                      'Sorts positions by the explicit pair (key, original position) with sorted(); '
                      'stability is stated directly, not inherited from a comparison policy.'),
        'mutants': (
            ('moves-past-equal-keys', 'Shifts records whose key is equal, losing stability.'),
            ('never-reaches-front', 'The inner loop stops at index 1, so nothing is inserted at the front.'),
            ('compares-whole-record', 'Compares whole records, so payloads break key ties.'),
        ),
        'sources': ('D. E. Knuth, The Art of Computer Programming, Vol. 3: Sorting and Searching, '
                    '2nd ed., Addison-Wesley, 1998, Section 5.2.1.',),
    },
    {
        'id': 'counting-sort-stable',
        'title': 'Stable counting sort with a key bound',
        'summary': ('Sorts (key, payload) records whose keys lie in a declared range by counting keys, '
                    'turning counts into starting positions and placing records in one forward pass; '
                    'equal keys keep input order and out-of-range keys are refused.'),
        'syllabus': ('adm2-14.1',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'SortedSequence', 'StableOrder',
                             'ExactIntegerArithmetic', 'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'bound: int; records: a tuple of (key, payload) pairs of int.',
            'outputs': "('ok', t) where t holds the records ordered by key, equal keys in input order.",
            'preconditions': ('bound >= 1.', 'Every key satisfies 0 <= key < bound.'),
            'postconditions': ('t is a permutation of records, nondecreasing by key.',
                               'Records with equal keys keep their input order.'),
            'failure': ("Checked in this order: ('reject', 'invalid-input') for malformed arguments; "
                        "('reject', 'invalid-key-bound') if bound < 1; ('reject', 'key-out-of-range') "
                        'if any key is outside 0..bound-1.'),
            'ties': 'Equal keys keep input order (stability).',
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'Three linear passes over records and one over the key range.',
            'resources': 'O(n + bound) time and space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('For bound 1, 2 and 3: all tuples of 0..4 records with key in '
                                   '{-1,0,1,2,3} and payload in {0,1} (11111 each); for bound 0 and -1: '
                                   'all such tuples of 0..1 records (11 each); five malformed inputs.'),
                   'case_count': 33360},
        'implementation': ('sources/counting_sort.py', 'counting_sort'),
        'reference': ('references/counting_sort.py', 'reference',
                      'For each key in increasing order, filters the input for that key; computes no '
                      'counts or positions.'),
        'mutants': (
            ('fills-from-end-scanning-forward', 'Places records from the end of each key block while '
             'scanning forward, reversing equal keys.'),
            ('misses-negative-keys', 'The range check omits the lower bound, so negative keys are '
             'not refused.'),
        ),
        'sources': ('T. H. Cormen, C. E. Leiserson, R. L. Rivest, C. Stein, Introduction to Algorithms, '
                    '3rd ed., MIT Press, 2009, Section 8.2.',
                    'D. E. Knuth, The Art of Computer Programming, Vol. 3, 2nd ed., 1998, Section 5.2 '
                    '(distribution counting).'),
    },
    {
        'id': 'quickselect',
        'title': 'Quickselect with three-way partition',
        'summary': ('Finds the value of a given 0-based rank in the sorted order of an integer tuple by '
                    'repeatedly partitioning the active window into smaller, equal and larger blocks '
                    'around its middle element; deterministic and duplicate-safe.'),
        'syllabus': ('adm2-14.3',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': 'values: a tuple of int; rank: int (0-based).',
            'outputs': "('ok', v) where v = sorted(values)[rank].",
            'preconditions': ('0 <= rank < len(values).',),
            'postconditions': ('Fewer than rank+1 elements of values are smaller than v, and at least '
                               'rank+1 elements are at most v.',),
            'failure': ("('reject', 'invalid-input') for malformed arguments, checked first; "
                        "('reject', 'rank-out-of-range') when rank < 0 or rank >= len(values), "
                        'including every rank for an empty tuple.'),
            'ties': 'Only a value is returned, so which of several equal elements is selected is unobservable.',
            'arithmetic': COMPARISONS,
            'effects': PURE,
            'termination': ('The pivot lies in the window, so the equal block is nonempty and each round '
                            'strictly shrinks the window.'),
            'resources': ('O(n^2) comparisons in the worst case for this fixed pivot rule; O(n) extra '
                          'space. ' + CHECK_LIMIT),
        },
        'domain': {'description': ('All tuples of length 0..6 over {0,1,2,3}, each with every rank '
                                   '-1..length (41870 cases); all 720 permutations of (0,...,5) with every '
                                   'rank 0..5 (4320 cases); four malformed inputs.'),
                   'case_count': 46194},
        'implementation': ('sources/quickselect.py', 'quickselect'),
        'reference': ('references/quickselect.py', 'reference',
                      'Counting characterization of rank by direct scans; no partitioning or sorting.'),
        'mutants': (
            ('greater-block-boundary', 'Treats rank equal to the start of the larger block as found.'),
            ('accepts-rank-equal-to-length', 'Admits rank == len(values) instead of refusing it; selecting '
             'that rank then raises, so this control is refuted by an exception.'),
            ('clamps-rank-equal-to-length', 'Admits rank == len(values) for a nonempty tuple and returns the '
             'largest value instead of refusing it.'),
            ('two-way-partition', 'Partitions into smaller and not-smaller blocks only, mixing equal '
             'and larger values.'),
        ),
        'sources': ('C. A. R. Hoare, Algorithm 65: Find, Communications of the ACM 4(7), 1961.',
                    'E. W. Dijkstra, A Discipline of Programming, Prentice-Hall, 1976, Chapter 14 '
                    '(the Dutch national flag problem).'),
    },
    {
        'id': 'binary-heap-priority-queue',
        'title': 'Binary-heap priority queue with first-in, first-out ties',
        'summary': ('Runs a sequence of push and pop operations on an array-based binary min-heap whose '
                    'entries are ordered by priority and then by push number, so equal priorities leave '
                    'in arrival order; popping an empty queue is an observed outcome.'),
        'syllabus': ('adm2-12.2',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'PreservesOriginalIndex', 'StableOrder',
                             'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': "operations: a tuple of ('push', priority) with int priority and ('pop',).",
            'outputs': ("('ok', t) with one observation per operation: ('pushed', size after the push), "
                        "('popped', priority, push number) or ('empty',)."),
            'preconditions': ('Every operation is well formed.',),
            'postconditions': ('Each pop returns the pending entry with the smallest (priority, push number).',
                               'Push numbers count push operations from 0, so they identify the original push.'),
            'failure': ("('reject', 'invalid-operation') if any operation is malformed, decided before any "
                        "operation runs; a pop on an empty queue observes ('empty',)."),
            'ties': 'Equal priorities are popped in push order (first in, first out).',
            'arithmetic': COMPARISONS,
            'effects': PURE,
            'termination': 'Each operation performs at most one sift, which moves strictly up or down the heap.',
            'resources': 'O(log n) comparisons per operation for n pending entries. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 21845 sequences of 0..7 operations over push 0, push 1, push 2 and '
                                   'pop; five malformed inputs.'),
                   'case_count': 21850},
        'implementation': ('sources/binary_heap.py', 'priority_queue'),
        'reference': ('references/binary_heap.py', 'reference',
                      'Unordered list of pending entries; each pop removes min() of the list. No heap order.'),
        'mutants': (
            ('ignores-right-child', 'Sift-down never compares with the right child.'),
            ('ties-ignore-push-order', 'Heap order compares priorities only, so equal priorities lose '
             'arrival order.'),
            ('pop-on-empty-fails', 'Has no empty-queue case, so popping an empty queue raises; this control '
             'is refuted by an exception.'),
            ('pop-on-empty-unobserved', "Skips every pop on an empty queue without recording ('empty',), so it "
             'returns one observation too few for each such pop.'),
        ),
        'sources': ('J. W. J. Williams, Algorithm 232: Heapsort, Communications of the ACM 7(6), 1964.',
                    'T. H. Cormen, C. E. Leiserson, R. L. Rivest, C. Stein, Introduction to Algorithms, '
                    '3rd ed., MIT Press, 2009, Section 6.5.'),
    },
    {
        'id': 'union-find',
        'title': 'Union-find with union by size and path compression',
        'summary': ('Processes union and same-set queries on a disjoint-set forest with union by size and '
                    'path compression, then reports for every element the smallest element of its final '
                    'set, which makes the result independent of representative choices.'),
        'syllabus': ('adm2-12.5',),
        'ontology_classes': ('AlgorithmFamily', 'SetInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': "size: int; operations: a tuple of ('union', a, b) and ('same', a, b) with int elements.",
            'outputs': ("('ok', (observations, labels)): one bool per operation, and labels[v] = the "
                        "smallest element in v's final set."),
            'preconditions': ('size >= 0.', 'Every element lies in 0..size-1.'),
            'postconditions': ("A union observes True exactly when its elements were in different sets.",
                               "A same-set query observes True exactly when its elements share a set.",
                               'labels describes the partition produced by all unions.'),
            'failure': ("('reject', 'invalid-input') for a malformed or negative size, a malformed "
                        'operation or an element out of range, decided before any operation runs.'),
            'ties': ('Union by size breaks equal sizes towards the first argument, but representatives are '
                     'never observable: labels use set minima.'),
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'Each find follows parent links that strictly approach a root.',
            'resources': ('Near-constant amortized time per operation (inverse Ackermann bound); O(size) '
                          'space. ' + CHECK_LIMIT),
        },
        'domain': {'description': ('For size 0..4: all sequences of 0..3 operations over union(a, b) for '
                                   'every ordered pair and same(a, b) for every pair a < b; for size 5: all '
                                   'sequences of 0..4 unions over the pairs a < b; seven malformed inputs.'),
                   'case_count': 24319},
        'implementation': ('sources/union_find.py', 'union_find'),
        'reference': ('references/union_find.py', 'reference',
                      'Quick-find: an explicit owner label per element, relabelled on every merge; no '
                      'parent pointers.'),
        'mutants': (
            ('links-element-not-root', 'Links the second element itself instead of its root, splitting its '
             'old tree.'),
            ('find-one-step', 'Find follows a single parent link, which is wrong below depth one.'),
            ('union-always-reports-merge', 'A union of two elements already together observes True.'),
        ),
        'sources': ('B. A. Galler, M. J. Fischer, An improved equivalence algorithm, Communications of the '
                    'ACM 7(5), 1964.',
                    'R. E. Tarjan, Efficiency of a good but not linear set union algorithm, Journal of the '
                    'ACM 22(2), 1975.'),
    },
    {
        'id': 'fenwick-tree',
        'title': 'Fenwick tree for point additions and prefix sums',
        'summary': ('Answers half-open prefix-sum queries over an integer array that receives point '
                    'additions, using a binary indexed tree; the one-dimensional, weighted, dynamic case of '
                    'range searching.'),
        'syllabus': ('adm2-17.6',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'ExactIntegerArithmetic', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': ("size: int; operations: a tuple of ('add', i, delta) and ('prefix', j) with int "
                       'fields, on an array of size zeros.'),
            'outputs': "('ok', t) where t holds, in order, the answer of every prefix query.",
            'preconditions': ('size >= 0.', '0 <= i < size for add.', '0 <= j <= size for prefix.'),
            'postconditions': ('prefix(j) equals the sum of elements 0..j-1 after all earlier additions; '
                               'prefix(0) is 0.',),
            'failure': ("('reject', 'invalid-input') for a malformed or negative size, a malformed operation "
                        'or an index out of range, decided before any operation runs.'),
            'ties': 'Not applicable: every query has a single integer answer.',
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'Update indices strictly increase past size; query indices strictly decrease to 0.',
            'resources': 'O(log size) per operation and O(size) space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('For size 0..16: all sequences of 0..2 operations over add(i, d) with d in '
                                   '{1, -2} and prefix(j); for size 0..5 also all sequences of exactly 3 '
                                   'such operations; seven malformed inputs.'),
                   'case_count': 22447},
        'implementation': ('sources/fenwick_tree.py', 'fenwick'),
        'reference': ('references/fenwick_tree.py', 'reference',
                      'Stores the plain array and sums the requested slice directly.'),
        'mutants': (
            ('update-stops-before-last-node', 'Additions never reach tree node size.'),
            ('prefix-includes-endpoint', 'Queries the closed prefix 0..j instead of 0..j-1.'),
            ('query-steps-by-one', 'Query steps down by one instead of clearing the lowest set bit.'),
        ),
        'sources': ('P. M. Fenwick, A new data structure for cumulative frequency tables, Software: '
                    'Practice and Experience 24(3), 1994.',),
    },
    {
        'id': 'sorted-array-dictionary',
        'title': 'Sorted-array dictionary with binary search',
        'summary': ('Maintains integer keys with values in a sorted array searched by binary search, '
                    'supporting insert or replace, delete, lookup and strict successor, each with an '
                    'explicit observation for present and absent keys.'),
        'syllabus': ('adm2-12.1', 'adm2-14.2'),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'SortedSequence', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': ("operations: a tuple of ('insert', key, value), ('delete', key), ('get', key) and "
                       "('successor', key) with int fields."),
            'outputs': ("('ok', t) with one observation per operation: insert gives ('inserted',) or "
                        "('replaced',); delete gives ('deleted',) or ('absent',); get gives ('found', value) "
                        "or ('absent',); successor gives ('found', k, value) or ('absent',)."),
            'preconditions': ('Every operation is well formed.',),
            'postconditions': ('Each key is stored at most once; insert of a stored key replaces its value.',
                               'successor(key) reports the smallest stored key strictly greater than key.'),
            'failure': ("('reject', 'invalid-operation') if any operation is malformed, decided before any "
                        'operation runs; absent keys are observed outcomes, not failures.'),
            'ties': 'Keys are unique, so no ties arise.',
            'arithmetic': COMPARISONS,
            'effects': PURE,
            'termination': 'Each binary search halves a finite interval until it is empty.',
            'resources': ('O(log n) comparisons per lookup, O(n) element moves per insert or delete. '
                          + CHECK_LIMIT),
        },
        'domain': {'description': ('All 69905 sequences of 0..4 operations over insert(k, v) for k in {0,1,2} '
                                   'and v in {0,1}, delete(k) and get(k) for k in {0,1,2}, and successor(k) '
                                   'for k in {-1,0,1,2}; five malformed inputs.'),
                   'case_count': 69910},
        'implementation': ('sources/sorted_dictionary.py', 'sorted_dictionary'),
        'reference': ('references/sorted_dictionary.py', 'reference',
                      'Built-in dict; successor by scanning every stored key. No binary search.'),
        'mutants': (
            ('successor-not-strict', 'Successor returns a stored key equal to the query.'),
            ('insert-duplicates-key', 'Insert of a stored key adds a second copy instead of replacing.'),
            ('delete-without-match-check', 'Delete of an absent key removes the next larger key.'),
        ),
        'sources': ('D. E. Knuth, The Art of Computer Programming, Vol. 3: Sorting and Searching, 2nd ed., '
                    'Addison-Wesley, 1998, Section 6.2.1.',),
    },
    {
        'id': 'gaussian-elimination-rational',
        'title': 'Exact Gaussian elimination over the rationals',
        'summary': ('Solves a square integer linear system exactly with rational arithmetic, exchanging '
                    'rows when a pivot is zero and finishing by back substitution; singular systems are '
                    'reported as an explicit outcome.'),
        'syllabus': ('adm2-13.1',),
        'ontology_classes': ('AlgorithmFamily', 'NumericInput', 'ExactRationalArithmetic', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'matrix: a tuple of n rows, each a tuple of n int (n >= 0); rhs: a tuple of n int.',
            'outputs': ("('ok', x) with x a tuple of n fractions.Fraction values when the matrix is "
                        "nonsingular; ('singular', None) otherwise."),
            'preconditions': ('The matrix is square and rhs has one entry per row.',),
            'postconditions': ('matrix times x equals rhs exactly.',
                               'The empty system (n = 0) is nonsingular with solution ().'),
            'failure': ("('reject', 'invalid-input') for a malformed, ragged or non-square argument; "
                        "('singular', None) when the determinant is zero."),
            'ties': 'Not applicable: a nonsingular system has exactly one solution.',
            'arithmetic': 'Exact rational arithmetic with fractions.Fraction; no floating point.',
            'effects': PURE,
            'termination': 'Fixed nested loops over n columns and rows.',
            'resources': ('O(n^3) rational operations; numerator and denominator sizes grow with the '
                          'entries. ' + CHECK_LIMIT),
        },
        'domain': {'description': ('The empty system; all 25 1x1 systems with entries in -2..2; all 256 2x2 '
                                   'matrices over {-1,0,1,2} with all 9 right-hand sides over {-1,0,1}; all '
                                   '19683 3x3 matrices over {-1,0,1} with right-hand side (1,-1,2); six '
                                   'malformed inputs.'),
                   'case_count': 22019},
        'implementation': ('sources/gaussian_elimination.py', 'solve'),
        'reference': ('references/gaussian_elimination.py', 'reference',
                      "Cramer's rule with Leibniz permutation-expansion determinants over the integers; "
                      'no elimination.'),
        'mutants': (
            ('no-row-exchange', 'Reports a singular system when a diagonal pivot is zero instead of '
             'exchanging rows.'),
            ('rhs-not-exchanged', 'Exchanges matrix rows but leaves the right-hand side in place.'),
            ('back-substitution-skips-last', 'Back substitution omits the last unknown from each row sum.'),
        ),
        'sources': ('T. H. Cormen, C. E. Leiserson, R. L. Rivest, C. Stein, Introduction to Algorithms, '
                    '3rd ed., MIT Press, 2009, Chapter 28.',
                    'G. H. Golub, C. F. Van Loan, Matrix Computations, 4th ed., Johns Hopkins University '
                    'Press, 2013, Chapter 3.'),
    },
    {
        'id': 'bareiss-determinant',
        'title': 'Fraction-free integer determinant (Bareiss)',
        'summary': ('Computes the determinant of a square integer matrix by fraction-free elimination in '
                    'which every update divides exactly by the previous pivot, exchanging rows (and '
                    'flipping the sign) when a pivot is zero.'),
        'syllabus': ('adm2-13.4',),
        'ontology_classes': ('AlgorithmFamily', 'NumericInput', 'ExactIntegerArithmetic', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'matrix: a tuple of n rows, each a tuple of n int (n >= 0).',
            'outputs': "('ok', d) with d the determinant as an int; the 0x0 matrix has determinant 1.",
            'preconditions': ('The matrix is square.',),
            'postconditions': ('d equals the signed sum over all permutations of the products of selected '
                               'entries.',),
            'failure': "('reject', 'invalid-input') for a malformed, ragged or non-square argument.",
            'ties': 'Not applicable: the determinant is a single integer.',
            'arithmetic': INTEGERS + ' Every division in the update is exact.',
            'effects': PURE,
            'termination': 'Fixed nested loops over n pivot steps.',
            'resources': 'O(n^3) integer operations on entries bounded by Hadamard-type bounds. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('The 0x0 matrix; all 5 1x1 and all 625 2x2 matrices over -2..2; all 19683 '
                                   '3x3 matrices over {-1,0,1}; four malformed inputs.'),
                   'case_count': 20318},
        'implementation': ('sources/determinant.py', 'determinant'),
        'reference': ('references/determinant.py', 'reference',
                      'Leibniz expansion over all permutations with the sign from the inversion count.'),
        'mutants': (
            ('exchange-keeps-sign', 'A row exchange does not flip the sign.'),
            ('no-exact-division', 'Never divides by the previous pivot, so earlier pivots stay as factors.'),
            ('zero-pivot-means-zero', 'Returns 0 at a zero pivot without searching for another pivot row.'),
        ),
        'sources': ("E. H. Bareiss, Sylvester's identity and multistep integer-preserving Gaussian "
                    'elimination, Mathematics of Computation 22(103), 1968.',),
    },
    {
        'id': 'strassen-matrix-multiplication',
        'title': "Strassen's matrix multiplication with padding",
        'summary': ('Multiplies integer matrices of compatible shapes with seven recursive block products '
                    'per level after zero-padding both operands to a common power-of-two size, then crops '
                    'the result; shape mismatches are refused.'),
        'syllabus': ('adm2-13.3',),
        'ontology_classes': ('AlgorithmFamily', 'NumericInput', 'ExactIntegerArithmetic', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'a: p rows of q int; b: q rows of r int; as tuples of tuples with p, q, r >= 1.',
            'outputs': "('ok', c) with c the p x r product, c[i][j] = sum over k of a[i][k] * b[k][j].",
            'preconditions': ('Both matrices are nonempty and rectangular.',
                              'The column count of a equals the row count of b.'),
            'postconditions': ('c equals the definitional product exactly.',),
            'failure': ("('reject', 'invalid-input') for an empty, ragged or non-integer matrix, checked "
                        "first; ('reject', 'shape-mismatch') when the inner dimensions differ."),
            'ties': 'Not applicable: the product is unique.',
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'Each recursion level halves the block size until 1x1 blocks.',
            'resources': ('O(s^log2(7)) multiplications for padded size s, plus O(s^2) additions per level. '
                          + CHECK_LIMIT),
        },
        'domain': {'description': ('For every shape p x q times q x r with p, q, r in 1..4, every pair of 0/1 '
                                   'unit matrices (a single entry 1): 3000 cases; all 6561 pairs of 2x2 '
                                   'matrices over {-1,0,2}; three shape mismatches; five malformed inputs.'),
                   'case_count': 9569},
        'implementation': ('sources/strassen.py', 'multiply'),
        'reference': ('references/strassen.py', 'reference',
                      'Definitional triple sum; no blocks, padding or recursion.'),
        'mutants': (
            ('m7-sign-error', 'The seventh block product adds a22 instead of subtracting it.'),
            ('off-diagonal-blocks-swapped', 'The upper-right and lower-left result blocks are exchanged.'),
            ('crops-to-inner-dimension', 'Crops result columns to the inner dimension q instead of r.'),
        ),
        'sources': ('V. Strassen, Gaussian elimination is not optimal, Numerische Mathematik 13, 1969.',),
    },
    {
        'id': 'miller-rabin-64',
        'title': 'Deterministic Miller-Rabin below 2^64',
        'summary': ('Decides primality of integers below 2^64 with strong probable-prime tests to the first '
                    'twelve prime bases after screening by those primes; correctness beyond the checked '
                    'domain rests on published strong-pseudoprime searches.'),
        'syllabus': ('adm2-13.8',),
        'ontology_classes': ('AlgorithmFamily', 'NumericInput', 'ExactIntegerArithmetic', 'BooleanResult',
                             'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'n: int.',
            'outputs': "('ok', True) if n is prime and ('ok', False) otherwise, including every n < 2.",
            'preconditions': ('n < 2**64.',),
            'postconditions': ('Within the checked domain the answer equals trial division. For other n '
                               'below 2**64 it relies on the cited result that no odd composite below about '
                               '3.18e23 is a strong pseudoprime to all twelve bases.',),
            'failure': ("('reject', 'invalid-input') for a non-int; ('reject', 'out-of-range') for "
                        'n >= 2**64.'),
            'ties': 'Not applicable: the result is one boolean.',
            'arithmetic': INTEGERS + ' Modular powers use the built-in three-argument pow.',
            'effects': PURE,
            'termination': 'At most twelve bases, each with at most log2(n) squarings.',
            'resources': 'O(log n) modular multiplications per base. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every integer from -3 to 65536; the strong pseudoprimes 2047, 1373653, '
                                   '25326001, 3215031751, 2152302898747, 3474749660383, 341550071728321 and '
                                   '3825123056546413051; the primes 4294967291 and 4294967311; the composites '
                                   '2^64-1 and 2^63; the out-of-range 2^64 and 2^64+1; three malformed inputs.'),
                   'case_count': 65557},
        'implementation': ('sources/miller_rabin.py', 'is_prime'),
        'reference': ('references/miller_rabin.py', 'reference',
                      'Trial division by 2 and every odd number up to the square root; no modular '
                      'exponentiation.'),
        'mutants': (
            ('four-bases', 'Uses only the bases 2, 3, 5 and 7.'),
            ('eleven-bases', 'Drops the twelfth base, 37.'),
            ('one-squaring-short', 'Never examines the last squaring.'),
            ('no-small-prime-guard', 'Screens only even numbers, so an odd base equal to n fails its own test.'),
        ),
        'sources': ("G. L. Miller, Riemann's hypothesis and tests for primality, Journal of Computer and "
                    'System Sciences 13(3), 1976.',
                    'M. O. Rabin, Probabilistic algorithm for testing primality, Journal of Number Theory '
                    '12(1), 1980.',
                    'C. Pomerance, J. L. Selfridge, S. S. Wagstaff Jr., The pseudoprimes to 25 * 10^9, '
                    'Mathematics of Computation 35(151), 1980.',
                    'G. Jaeschke, On strong pseudoprimes to several bases, Mathematics of Computation '
                    '61(204), 1993.',
                    'J. Sorenson, J. Webster, Strong pseudoprimes to twelve prime bases, Mathematics of '
                    'Computation 86(304), 2017.'),
    },
    {
        'id': 'modular-inverse',
        'title': 'Modular inverse by the extended Euclidean algorithm',
        'summary': ('Finds the inverse of an integer modulo a positive modulus with the extended Euclidean '
                    'algorithm, normalized into the range 0..modulus-1, or reports the common factor when '
                    'no inverse exists.'),
        'syllabus': ('adm2-13.9',),
        'ontology_classes': ('AlgorithmFamily', 'NumericInput', 'ExactIntegerArithmetic', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'a: int; modulus: int.',
            'outputs': ("('ok', x) with 0 <= x < modulus and a*x - 1 divisible by modulus; "
                        "('no-inverse', g) with g = gcd(a, modulus) > 1 otherwise."),
            'preconditions': ('modulus >= 1.',),
            'postconditions': ("For modulus 1 the result is ('ok', 0).", 'x is the unique such residue.'),
            'failure': ("('reject', 'invalid-input') for a non-int argument; ('reject', 'invalid-modulus') "
                        "for modulus < 1; ('no-inverse', g) when a and modulus share a factor."),
            'ties': 'Not applicable: the residue is unique.',
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'Remainders strictly decrease and stay nonnegative.',
            'resources': 'O(log modulus) division steps. ' + CHECK_LIMIT,
        },
        'domain': {'description': 'Every a in -40..40 with every modulus in -2..40; three malformed inputs.',
                   'case_count': 3486},
        'implementation': ('sources/modular_inverse.py', 'modular_inverse'),
        'reference': ('references/modular_inverse.py', 'reference',
                      'Searches every residue for an inverse and finds the gcd by a downward divisor scan.'),
        'mutants': (
            ('unnormalized-result', 'Returns the Bezout coefficient without reducing it into 0..modulus-1.'),
            ('ignores-common-factor', 'Reports an inverse even when the gcd exceeds 1.'),
            ('rejects-modulus-one', 'Refuses modulus 1, whose inverse is 0.'),
        ),
        'sources': ('D. E. Knuth, The Art of Computer Programming, Vol. 2: Seminumerical Algorithms, 3rd '
                    'ed., Addison-Wesley, 1997, Section 4.5.2.',
                    'T. H. Cormen, C. E. Leiserson, R. L. Rivest, C. Stein, Introduction to Algorithms, '
                    '3rd ed., MIT Press, 2009, Section 31.2.'),
    },
    {
        'id': 'modular-exponentiation',
        'title': 'Modular exponentiation by square-and-multiply',
        'summary': ('Raises an integer to a nonnegative power modulo a positive modulus by right-to-left '
                    'binary square-and-multiply, reducing after every product; results always lie in '
                    '0..modulus-1.'),
        'syllabus': ('adm2-13.9',),
        'ontology_classes': ('AlgorithmFamily', 'NumericInput', 'ExactIntegerArithmetic', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'base: int; exponent: int; modulus: int.',
            'outputs': "('ok', r) with r = base**exponent mod modulus and 0 <= r < modulus.",
            'preconditions': ('modulus >= 1.', 'exponent >= 0.'),
            'postconditions': ('0**0 is taken as 1 before reduction; modulus 1 always gives 0.',),
            'failure': ("Checked in this order: ('reject', 'invalid-input') for a non-int argument, "
                        "('reject', 'invalid-modulus') for modulus < 1, ('reject', 'negative-exponent') for "
                        'exponent < 0.'),
            'ties': 'Not applicable: the residue is unique.',
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'The remaining exponent is halved on every step.',
            'resources': 'O(log exponent) modular multiplications. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every base in -6..6, exponent in -1..16 and modulus in -1..10; three '
                                   'malformed inputs.'),
                   'case_count': 2811},
        'implementation': ('sources/modular_power.py', 'modular_power'),
        'reference': ('references/modular_power.py', 'reference',
                      'Repeated multiplication with unbounded integers and one final reduction.'),
        'mutants': (
            ('unreduced-start', 'Starts from 1 instead of 1 mod modulus, which is wrong for modulus 1.'),
            ('squares-before-multiplying', 'Squares before using the current bit.'),
            ('drops-top-bit', 'Stops before multiplying in the highest set bit.'),
        ),
        'sources': ('D. E. Knuth, The Art of Computer Programming, Vol. 2: Seminumerical Algorithms, 3rd '
                    'ed., Addison-Wesley, 1997, Section 4.6.3.',
                    'T. H. Cormen, C. E. Leiserson, R. L. Rivest, C. Stein, Introduction to Algorithms, '
                    '3rd ed., MIT Press, 2009, Section 31.6.'),
    },
    {
        'id': 'subset-sum',
        'title': 'Subset sum with the lexicographically smallest witness',
        'summary': ('Decides whether some subset of nonnegative integers reaches a target with a table of '
                    'reachable sums, then rebuilds the lexicographically smallest index tuple that does, or '
                    'reports that none exists.'),
        'syllabus': ('adm2-13.10',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'ExactIntegerArithmetic',
                             'PreservesOriginalIndex', 'PureFunction', 'Deterministic'),
        'contract': {
            'inputs': 'values: a tuple of int; target: int.',
            'outputs': ("('ok', indices) with indices the smallest strictly increasing index tuple, in "
                        "Python tuple order, whose values sum to target; ('no-subset', None) if none exists."),
            'preconditions': ('target >= 0 and every value >= 0.',),
            'postconditions': ('The selected values sum to target.',
                               'Target 0 gives the empty tuple.'),
            'failure': ("('reject', 'invalid-input') for malformed arguments, checked first; "
                        "('reject', 'negative-number') if target or a value is negative; "
                        "('no-subset', None) when the target is unreachable."),
            'ties': ('Among all witnesses the smallest index tuple in Python order wins; a proper prefix is '
                     'smaller than its extensions, so zero values are not appended once the target is met.'),
            'arithmetic': INTEGERS + ' Sets of sums are integer bitsets.',
            'effects': PURE,
            'termination': 'One pass to build the table and one pass to rebuild the witness.',
            'resources': ('Pseudo-polynomial: O(n * target) bit operations and O(n * target) bits of '
                          'space. ' + CHECK_LIMIT),
        },
        'domain': {'description': ('Every tuple of length 0..5 over {0,1,2,3} with every target 0..7 (10920 '
                                   'cases); five malformed or negative inputs.'),
                   'case_count': 10925},
        'implementation': ('sources/subset_sum.py', 'subset_sum'),
        'reference': ('references/subset_sum.py', 'reference',
                      'Enumerates every index combination and keeps the smallest matching one; no table.'),
        'mutants': (
            ('takes-without-lookahead', 'Takes any value that fits without checking that the rest can '
             'still be completed.'),
            ('continues-after-target', 'Keeps appending zero values after the target is met.'),
            ('table-skips-last-value', 'The table of reachable sums ignores the last value.'),
        ),
        'sources': ('R. Bellman, Dynamic Programming, Princeton University Press, 1957.',
                    'J. Kleinberg, E. Tardos, Algorithm Design, Addison-Wesley, 2006, Section 6.4.'),
    },
    {
        'id': 'next-permutation',
        'title': 'Lexicographic next permutation of a multiset',
        'summary': ('Computes the lexicographically next arrangement of an integer tuple that may contain '
                    'repeats, by finding the rightmost ascent, swapping in the next larger value and '
                    'reversing the suffix; the greatest arrangement is reported as the last one.'),
        'syllabus': ('adm2-14.4',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'CombinatorialGeneration', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'values: a tuple of int (repetitions allowed).',
            'outputs': ("('ok', t) with t the smallest arrangement of the same multiset that is greater than "
                        "values; ('last', None) when none exists."),
            'preconditions': ('values is a tuple of int.',),
            'postconditions': ('t is a rearrangement of values and no rearrangement lies strictly between '
                               'values and t in lexicographic order.',),
            'failure': ("('reject', 'invalid-input') for malformed input; ('last', None) for a nonincreasing "
                        'tuple, including lengths 0 and 1.'),
            'ties': 'Repeated values are handled as a multiset: equal arrangements are not repeated.',
            'arithmetic': COMPARISONS,
            'effects': PURE,
            'termination': 'Two right-to-left scans and one reversal.',
            'resources': 'O(n) time and space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 1093 tuples of length 0..6 over {0,1,2}; all 720 permutations of '
                                   '(0,...,5); three malformed inputs.'),
                   'case_count': 1816},
        'implementation': ('sources/next_permutation.py', 'next_permutation'),
        'reference': ('references/next_permutation.py', 'reference',
                      'Generates every arrangement with itertools.permutations and takes the minimum of '
                      'those greater than the input.'),
        'mutants': (
            ('pivot-stops-at-equal', 'The ascent scan stops at equal neighbours, which breaks repeated '
             'values.'),
            ('suffix-not-reversed', 'Swaps but leaves the suffix in decreasing order.'),
            ('wraps-to-first', 'Returns the smallest arrangement instead of reporting the last one.'),
        ),
        'sources': ('D. E. Knuth, The Art of Computer Programming, Vol. 4A: Combinatorial Algorithms, '
                    'Part 1, Addison-Wesley, 2011, Section 7.2.1.2 (Algorithm L).',),
    },
    {
        'id': 'gray-code-subsets',
        'title': 'Subsets in binary reflected Gray code order',
        'summary': ('Lists every subset of {0,...,n-1} so that consecutive subsets differ by exactly one '
                    'element, starting from the empty set, by toggling the element given by the lowest set '
                    'bit of the step number.'),
        'syllabus': ('adm2-14.5',),
        'ontology_classes': ('AlgorithmFamily', 'NumericInput', 'CombinatorialGeneration', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'n: int.',
            'outputs': "('ok', t) with t the 2**n subsets as sorted tuples in binary reflected Gray code order.",
            'preconditions': ('0 <= n <= 12.',),
            'postconditions': ('t starts with () and lists every subset exactly once.',
                               'Consecutive subsets differ in exactly one element.'),
            'failure': ("('reject', 'invalid-input') for a non-int; ('reject', 'out-of-range') for n < 0 or "
                        'n > 12.'),
            'ties': 'Not applicable: the order is fully determined.',
            'arithmetic': 'Integer bit operations only.',
            'effects': PURE,
            'termination': 'Exactly 2**n - 1 toggle steps.',
            'resources': 'Output-sized: O(n * 2**n) time and space, bounded by the n <= 12 limit. ' + CHECK_LIMIT,
        },
        'domain': {'description': 'Every n in -2..13 and three malformed inputs.',
                   'case_count': 19},
        'implementation': ('sources/gray_code.py', 'gray_subsets'),
        'reference': ('references/gray_code.py', 'reference',
                      'Reflection construction on lists of subsets; never inspects bits.'),
        'mutants': (
            ('toggles-highest-bit', 'Toggles the element of the highest set bit of the step number.'),
            ('binary-counting-order', 'Lists subsets in plain binary counting order.'),
        ),
        'sources': ('F. Gray, Pulse code communication, U.S. Patent 2,632,058, 1953.',
                    'D. E. Knuth, The Art of Computer Programming, Vol. 4A, Addison-Wesley, 2011, '
                    'Section 7.2.1.1.'),
    },
    {
        'id': 'integer-partitions',
        'title': 'Integer partitions in reverse lexicographic order',
        'summary': ('Lists every partition of n as a nonincreasing tuple of positive parts, from (n,) down '
                    'to all ones, by a successor rule that lowers the rightmost part above one and refills '
                    'with the largest allowed parts.'),
        'syllabus': ('adm2-14.6',),
        'ontology_classes': ('AlgorithmFamily', 'NumericInput', 'CombinatorialGeneration', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'n: int.',
            'outputs': ("('ok', t) with t every partition of n as a nonincreasing tuple of positive ints, in "
                        'reverse lexicographic order.'),
            'preconditions': ('0 <= n <= 30.',),
            'postconditions': ('Each partition appears exactly once; n = 0 gives ((),).',),
            'failure': ("('reject', 'invalid-input') for a non-int; ('reject', 'out-of-range') for n < 0 or "
                        'n > 30.'),
            'ties': 'Not applicable: the order is fully determined.',
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'Each successor step yields a lexicographically smaller partition; it stops at all ones.',
            'resources': 'Output-sized: p(30) = 5604 partitions at most. ' + CHECK_LIMIT,
        },
        'domain': {'description': 'Every n in -2..31 and three malformed inputs.',
                   'case_count': 37},
        'implementation': ('sources/integer_partitions.py', 'partitions'),
        'reference': ('references/integer_partitions.py', 'reference',
                      'Recursive generation by first part, ordered afterwards with sorted(reverse=True).'),
        'mutants': (
            ('forgets-decremented-unit', 'Does not give back the unit removed from the decreased part.'),
            ('increasing-order', 'Lists the partitions in increasing lexicographic order.'),
            ('zero-has-no-partition', 'Returns no partitions for n = 0 instead of the empty partition.'),
        ),
        'sources': ('D. E. Knuth, The Art of Computer Programming, Vol. 4A, Addison-Wesley, 2011, '
                    'Section 7.2.1.4.',),
    },
    {
        'id': 'two-satisfiability',
        'title': '2-SAT with the lexicographically smallest assignment',
        'summary': ('Decides a 2-CNF formula through strongly connected components of its implication graph '
                    'and, when satisfiable, fixes variables in order to False whenever that stays '
                    'satisfiable, giving the smallest satisfying assignment.'),
        'syllabus': ('adm2-14.10',),
        'ontology_classes': ('AlgorithmFamily', 'SetInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': ('variables: int n; clauses: a tuple of pairs (a, b) of nonzero int literals, where k '
                       'means variable k is true and -k means it is false.'),
            'outputs': ("('ok', assignment) with a tuple of n bools for variables 1..n; "
                        "('unsatisfiable', None) if no assignment satisfies every clause."),
            'preconditions': ('n >= 0 and every literal satisfies 1 <= |literal| <= n.',),
            'postconditions': ('The assignment satisfies every clause.',
                               'It is the smallest satisfying assignment in lexicographic order with '
                               'False < True.'),
            'failure': ("('reject', 'invalid-input') for any malformed argument; ('unsatisfiable', None) "
                        'when no assignment works.'),
            'ties': 'Among satisfying assignments the lexicographically smallest (False first) is returned.',
            'arithmetic': 'Integer indexing only.',
            'effects': PURE,
            'termination': 'n + 1 satisfiability tests, each two linear graph searches.',
            'resources': 'O(n * (n + m)) for m clauses. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('For n in 0..3 variables, every multiset of 0..4 clauses over the '
                                   'unordered literal pairs (a, b) with a <= b, in sorted order (13687 '
                                   'cases); six malformed inputs.'),
                   'case_count': 13693},
        'implementation': ('sources/two_sat.py', 'satisfying_assignment'),
        'reference': ('references/two_sat.py', 'reference',
                      'Tries every assignment in lexicographic order and returns the first satisfying one.'),
        'mutants': (
            ('missing-contrapositive', 'Adds only one of the two implications for each clause.'),
            ('prefers-true', 'Fixes each variable to True first, giving a larger assignment.'),
        ),
        'sources': ('B. Aspvall, M. F. Plass, R. E. Tarjan, A linear-time algorithm for testing the truth '
                    'of certain quantified boolean formulas, Information Processing Letters 8(3), 1979.',
                    'M. Sharir, A strong-connectivity algorithm and its applications in data flow analysis, '
                    'Computers and Mathematics with Applications 7(1), 1981.'),
    },
    {
        'id': 'connected-components',
        'title': 'Connected components labelled by smallest vertex',
        'summary': ('Labels every vertex of an undirected graph with the smallest vertex of its connected '
                    'component, using iterative depth-first search started from each unlabelled vertex in '
                    'increasing order; loops and repeated edges are harmless.'),
        'syllabus': ('adm2-15.1',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of (u, v) int pairs, undirected.',
            'outputs': "('ok', labels) with labels[v] the smallest vertex in v's connected component.",
            'preconditions': ('n >= 0 and every endpoint lies in 0..n-1.',),
            'postconditions': ('labels[u] == labels[v] exactly when u and v are connected.',
                               'labels[v] <= v, with equality for the smallest vertex of each component.'),
            'failure': "('reject', 'invalid-input') for any malformed argument.",
            'ties': 'Not applicable: the labelling is canonical.',
            'arithmetic': 'Integer indexing only.',
            'effects': PURE,
            'termination': 'Each vertex is pushed at most once.',
            'resources': 'O(n + m) time and space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 33868 simple graphs on 0..6 vertices (edges u < v in increasing '
                                   'order); all 820 sequences of 0..3 edges on 3 vertices over the 9 ordered '
                                   'pairs, including self-loops and repeats; six malformed inputs.'),
                   'case_count': 34694},
        'implementation': ('sources/connected_components.py', 'components'),
        'reference': ('references/connected_components.py', 'reference',
                      'Repeated minimum-label propagation along edges until a fixed point; no search.'),
        'mutants': (
            ('directed-edges-only', 'Records each edge in one direction only.'),
            ('labels-by-component-number', 'Labels components 0, 1, 2, ... instead of by smallest vertex.'),
        ),
        'sources': ('J. Hopcroft, R. Tarjan, Algorithm 447: Efficient algorithms for graph manipulation, '
                    'Communications of the ACM 16(6), 1973.',),
    },
    {
        'id': 'floyd-warshall',
        'title': 'Floyd-Warshall all-pairs shortest paths',
        'summary': ('Computes least walk weights between all ordered pairs of a directed graph with possibly '
                    'negative arc weights by relaxing through each intermediate vertex in turn, and reports '
                    'a negative cycle whenever a diagonal entry turns negative.'),
        'syllabus': ('adm2-15.4',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'WeightedGraphInput', 'ExactIntegerArithmetic',
                             'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'n: int; arcs: a tuple of directed (u, v, w) int triples.',
            'outputs': ("('ok', dist) with dist an n x n tuple: dist[u][v] the least walk weight, None when "
                        "unreachable, 0 on the diagonal; ('negative-cycle', None) if some cycle has negative "
                        'total weight.'),
            'preconditions': ('n >= 0; endpoints in 0..n-1; no self-loops; no repeated (u, v) pair.',),
            'postconditions': ('Without negative cycles, dist[u][v] is the least total weight over all '
                               'u-to-v walks.',),
            'failure': ("('reject', 'invalid-input') for malformed input, a self-loop or a repeated arc; "
                        "('negative-cycle', None) when any negative cycle exists, reachable or not."),
            'ties': 'Not applicable: only weights are reported, not paths.',
            'arithmetic': INTEGERS + ' None stands for an infinite distance.',
            'effects': PURE,
            'termination': 'Three nested loops of n iterations.',
            'resources': 'O(n^3) time and O(n^2) space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('For n in 0..3, every assignment to each ordered pair u != v of no arc or '
                                   'a weight in {-1,0,1,3}, arcs in increasing (u, v) order (15652 cases); for '
                                   'n = 4, every subset of the 12 arcs weighted by the table (3u+2v) mod 5 - 1 '
                                   'and every subset weighted by (u+2v) mod 4 (8192 cases); five malformed '
                                   'inputs.'),
                   'case_count': 23849},
        'implementation': ('sources/floyd_warshall.py', 'all_pairs'),
        'reference': ('references/floyd_warshall.py', 'reference',
                      'Enumerates simple cycles to detect negative ones, then least weight over all simple '
                      'paths per pair; no dynamic programming.'),
        'mutants': (
            ('intermediate-loop-innermost', 'Nests the intermediate-vertex loop inside the pair loops.'),
            ('no-negative-cycle-check', 'Returns the matrix even when a negative cycle exists.'),
            ('zero-weight-as-missing', 'Drops arcs whose weight is 0.'),
        ),
        'sources': ('R. W. Floyd, Algorithm 97: Shortest path, Communications of the ACM 5(6), 1962.',
                    'S. Warshall, A theorem on Boolean matrices, Journal of the ACM 9(1), 1962.',
                    "B. Roy, Transitivite et connexite, Comptes Rendus de l'Academie des Sciences 249, 1959."),
    },
    {
        'id': 'warshall-transitive-closure',
        'title': "Warshall's transitive closure",
        'summary': ('Computes, for every vertex of a directed graph, the set of vertices reachable by a walk '
                    'of at least one arc, by admitting each vertex in turn as an allowed intermediate; a '
                    'vertex reaches itself only through a cycle.'),
        'syllabus': ('adm2-15.5',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': 'n: int; arcs: a tuple of directed (u, v) int pairs.',
            'outputs': ("('ok', reach) with reach[u] the sorted tuple of vertices v reachable from u by a "
                        'walk of length at least 1.'),
            'preconditions': ('n >= 0 and endpoints in 0..n-1; self-loops and repeated arcs allowed.',),
            'postconditions': ('u is in reach[u] exactly when u lies on a cycle (a self-loop counts).',),
            'failure': "('reject', 'invalid-input') for any malformed argument.",
            'ties': 'Not applicable: the relation is unique.',
            'arithmetic': 'Boolean operations only.',
            'effects': PURE,
            'termination': 'Three nested loops of n iterations.',
            'resources': 'O(n^3) time and O(n^2) space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 531 directed graphs with self-loops allowed on 0..3 vertices and all '
                                   '4096 loop-free directed graphs on 4 vertices, arcs in increasing order; '
                                   'four malformed inputs.'),
                   'case_count': 4631},
        'implementation': ('sources/transitive_closure.py', 'closure'),
        'reference': ('references/transitive_closure.py', 'reference',
                      'Union of boolean matrix powers A, A^2, ..., A^n; no Warshall rounds.'),
        'mutants': (
            ('reflexive-closure', 'Marks every vertex as reaching itself.'),
            ('intermediate-loop-innermost', 'Nests the intermediate-vertex loop inside the pair loops.'),
            ('skips-last-intermediate', 'Never admits vertex n-1 as an intermediate.'),
        ),
        'sources': ('S. Warshall, A theorem on Boolean matrices, Journal of the ACM 9(1), 1962.',
                    "B. Roy, Transitivite et connexite, Comptes Rendus de l'Academie des Sciences 249, 1959."),
    },
    {
        'id': 'prim-minimum-spanning-tree',
        'title': "Prim's minimum spanning tree with index tie-breaking",
        'summary': ("Grows a minimum spanning tree from vertex 0 in the array form of Prim's algorithm, "
                    'comparing edges by weight and then by input position, which makes the returned tree '
                    'unique; disconnected graphs are reported as such.'),
        'syllabus': ('adm2-15.3',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'WeightedGraphInput', 'ExactIntegerArithmetic',
                             'PreservesOriginalIndex', 'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of undirected (u, v, w) int triples; parallel edges allowed.',
            'outputs': ("('ok', (total, indices)) with indices the sorted input positions of the tree edges "
                        "and total their weight; ('disconnected', None) if the graph is not connected."),
            'preconditions': ('n >= 1; endpoints in 0..n-1; no self-loops.',),
            'postconditions': ('The edges form a spanning tree of least total weight.',
                               'Among such trees it is the unique minimum for the order (weight, position).'),
            'failure': ("('reject', 'invalid-input') for malformed input, n < 1 or a self-loop; "
                        "('disconnected', None) when no spanning tree exists."),
            'ties': ('Edges are ordered by (weight, input position); among minimum-weight trees the result '
                     'is the one with the smallest sum of positions.'),
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'n - 1 rounds, each adding one vertex to the tree.',
            'resources': 'O(n^2 + m) time and O(n + m) space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('For n in 1..4, each pair u < v absent or with weight in {0,1,2}, edges in '
                                   'increasing pair order (4165 cases); for n in {2,3}, every sequence of 0..4 '
                                   'edges with either orientation and weight in {1,2}, so parallel edges and '
                                   'every listing order occur (22962 cases); six malformed inputs.'),
                   'case_count': 27133},
        'implementation': ('sources/prim_mst.py', 'minimum_spanning_tree'),
        'reference': ('references/prim_mst.py', 'reference',
                      'Enumerates every set of n-1 edges, keeps spanning ones, and minimizes (total weight, '
                      'sum of positions); no greedy growth.'),
        'mutants': (
            ('ties-by-vertex', 'Breaks equal weights by vertex number and keeps the first edge seen.'),
            ('keys-from-start-only', 'Scans only the edges of vertex 0, never those of later tree vertices.'),
            ('partial-tree-reported', "Reports the tree of vertex 0's component when the graph is "
             'disconnected.'),
        ),
        'sources': ('V. Jarnik, O jistem problemu minimalnim, Prace Moravske Prirodovedecke Spolecnosti 6, '
                    '1930.',
                    'R. C. Prim, Shortest connection networks and some generalizations, Bell System '
                    'Technical Journal 36(6), 1957.',
                    'E. W. Dijkstra, A note on two problems in connexion with graphs, Numerische Mathematik '
                    '1, 1959.'),
    },
    {
        'id': 'edmonds-karp-max-flow',
        'title': 'Edmonds-Karp maximum flow with minimum cut',
        'summary': ('Computes a maximum flow value by augmenting along shortest residual paths found by '
                    'breadth-first search, and reports the vertices still reachable from the source, the '
                    'smallest source side of a minimum cut.'),
        'syllabus': ('adm2-15.9',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'WeightedGraphInput', 'ExactIntegerArithmetic',
                             'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': ('n: int; arcs: a tuple of directed (u, v, capacity) int triples; source, sink: int. '
                       'Parallel arcs add their capacities.'),
            'outputs': ("('ok', (value, side)) with value the maximum flow value and side the sorted tuple of "
                        'vertices reachable from source in the final residual graph.'),
            'preconditions': ('n >= 2; endpoints in 0..n-1; no self-loops; capacities >= 0; '
                              'source != sink, both in range.',),
            'postconditions': ('value equals the least capacity of a cut separating source from sink.',
                               'side is the intersection of all minimum cut source sides, the same for every '
                               'maximum flow.'),
            'failure': "('reject', 'invalid-input') for any malformed argument or violated precondition.",
            'ties': ('Breadth-first search scans vertices in increasing order; the output does not depend on '
                     'which maximum flow is found.'),
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'Each augmentation raises the flow by at least 1 and the value is bounded.',
            'resources': 'O(n * m) augmentations of O(n^2) work each in this matrix form. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('(A) n in {2,3}, source 0, sink n-1, capacity 0..2 on every ordered pair '
                                   '(738); (B) n = 4, every unit-capacity subset of the 12 arcs (4096); (C) '
                                   'n = 4, capacity 0..3 on the 6 pairs u < v (4096); (D) n = 3, every sequence '
                                   'of 0..3 arcs with capacity 1 or 2 (1885); (E) n = 3, every source != sink '
                                   'with every unit-capacity arc subset (384); (F) n = 6, every subset of a '
                                   '7-arc gadget whose first breadth-first path must later be rerouted (128); '
                                   '(G) seven malformed inputs.'),
                   'case_count': 11334},
        'implementation': ('sources/max_flow.py', 'max_flow'),
        'reference': ('references/max_flow.py', 'reference',
                      'Enumerates all source-sink cuts, takes the least capacity and intersects the minimum '
                      'cuts; never builds a flow.'),
        'mutants': (
            ('no-reverse-residual', 'Never adds reverse residual capacity, so flow cannot be rerouted.'),
            ('parallel-arcs-overwrite', 'The last parallel arc replaces earlier ones instead of adding.'),
            ('amount-from-last-arc', 'Augments by the residual of the arc into the sink, not the bottleneck.'),
        ),
        'sources': ('J. Edmonds, R. M. Karp, Theoretical improvements in algorithmic efficiency for network '
                    'flow problems, Journal of the ACM 19(2), 1972.',
                    'L. R. Ford Jr., D. R. Fulkerson, Maximal flow through a network, Canadian Journal of '
                    'Mathematics 8, 1956.'),
    },
    {
        'id': 'bipartite-matching-augmenting',
        'title': 'Bipartite matching by augmenting paths with a Konig cover',
        'summary': ('Finds a maximum matching of a bipartite graph by augmenting paths and derives a minimum '
                    'vertex cover by alternating search from unmatched left vertices; the reported cover is '
                    'the same for every maximum matching.'),
        'syllabus': ('adm2-15.6',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': 'left, right: int vertex counts; edges: a tuple of (l, r) int pairs.',
            'outputs': ("('ok', (size, cover_left, cover_right)) with size the maximum matching size and the "
                        'cover as two sorted tuples.'),
            'preconditions': ('left, right >= 0; 0 <= l < left and 0 <= r < right; repeats allowed.',),
            'postconditions': ('cover_left plus cover_right covers every edge and has exactly size vertices.',
                               'cover_left is the set of left vertices matched by every maximum matching; '
                               'cover_right is the neighbourhood of the remaining left vertices.'),
            'failure': "('reject', 'invalid-input') for any malformed argument.",
            'ties': ('Which maximum matching is found is unobservable: the size and this cover are the same '
                     'for all of them.'),
            'arithmetic': 'Integer indexing only.',
            'effects': PURE,
            'termination': 'One augmenting search per left vertex, each visiting a right vertex at most once.',
            'resources': 'O(left * m) time. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every bipartite graph with 0..3 left and 0..3 right vertices (689) or with '
                                   '(3, 4) or (4, 3) vertices (8192), edges in increasing order; every sequence '
                                   'of 0..3 edges on 2 + 2 vertices with repeats in any order (85); five '
                                   'malformed inputs.'),
                   'case_count': 8971},
        'implementation': ('sources/bipartite_matching.py', 'matching'),
        'reference': ('references/bipartite_matching.py', 'reference',
                      'Enumerates every matching, then derives the cover from the left vertices left '
                      'unmatched by some maximum matching; no augmenting paths.'),
        'mutants': (
            ('greedy-without-augmenting', 'Matches each left vertex to its first free neighbour, never '
             'rearranging.'),
            ('search-from-every-left-vertex', 'Starts the alternating search from all left vertices.'),
            ('cover-is-matched-left', 'Reports the matched left vertices as the cover.'),
        ),
        'sources': ('H. W. Kuhn, The Hungarian method for the assignment problem, Naval Research Logistics '
                    'Quarterly 2, 1955.',
                    'C. Berge, Two theorems in graph theory, Proceedings of the National Academy of Sciences '
                    '43(9), 1957.',
                    'D. Konig, Graphok es matrixok, Matematikai es Fizikai Lapok 38, 1931.'),
    },
    {
        'id': 'hierholzer-eulerian-trail',
        'title': "Hierholzer's Eulerian trail, smallest first",
        'summary': ("Finds an Eulerian trail of a directed multigraph with Hierholzer's algorithm, always "
                    'taking the unused arc with the smallest target, after checking degree balance; the '
                    'claim checked is that this yields the lexicographically smallest trail.'),
        'syllabus': ('adm2-15.7',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': 'n: int; arcs: a tuple of directed (u, v) int pairs; self-loops and repeats allowed.',
            'outputs': ("('ok', trail) with the vertex sequence of an Eulerian trail, () for no arcs; "
                        "('no-trail', None) when none exists."),
            'preconditions': ('n >= 0 and endpoints in 0..n-1.',),
            'postconditions': ('trail has len(arcs) + 1 vertices and uses every arc exactly once.',
                               'Within the checked domain, trail is the lexicographically smallest such '
                               'vertex sequence.'),
            'failure': ("('reject', 'invalid-input') for malformed input; ('no-trail', None) when degrees are "
                        'unbalanced or the arcs are not all reachable from the start.'),
            'ties': ('Parallel arcs are interchangeable; among trails the smallest vertex sequence is '
                     'returned, starting at the vertex with surplus out-degree if there is one.'),
            'arithmetic': 'Integer indexing only.',
            'effects': PURE,
            'termination': 'Every arc is pushed and popped once.',
            'resources': 'O(m log m) time for sorting arcs, O(n + m) space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every arc multiset in sorted order with self-loops allowed: at most 3 arcs '
                                   'on 1 vertex, 4 on 2, 6 on 3 and 4 on 4 vertices, plus n = 0 (9925 cases); '
                                   'all 820 sequences of 0..3 arcs on 3 vertices in any order; five malformed '
                                   'inputs.'),
                   'case_count': 10750},
        'implementation': ('sources/eulerian_trail.py', 'eulerian_trail'),
        'reference': ('references/eulerian_trail.py', 'reference',
                      'Exhaustive depth-first search over trails in lexicographic order; no degree '
                      'conditions.'),
        'mutants': (
            ('start-at-smallest-vertex', 'Ignores the vertex with surplus out-degree when choosing the start.'),
            ('largest-target-first', 'Follows the largest target first, giving a larger trail.'),
            ('no-connectivity-check', 'Reports a walk that misses unreachable arcs.'),
        ),
        'sources': ('C. Hierholzer, C. Wiener, Uber die Moglichkeit, einen Linienzug ohne Wiederholung und '
                    'ohne Unterbrechung zu umfahren, Mathematische Annalen 6, 1873.',),
    },
    {
        'id': 'bipartiteness-two-colouring',
        'title': 'Bipartiteness with the smallest two-colouring',
        'summary': ('Decides whether an undirected graph is bipartite by breadth-first two-colouring from each '
                    'uncoloured vertex in increasing order, returning the lexicographically smallest proper '
                    'colouring or reporting an odd cycle.'),
        'syllabus': ('adm2-16.7',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of undirected (u, v) int pairs.',
            'outputs': ("('ok', colours) with a tuple of 0/1 colours; ('not-bipartite', None) when no proper "
                        'two-colouring exists.'),
            'preconditions': ('n >= 0 and endpoints in 0..n-1; repeats allowed; a self-loop makes the graph '
                              'non-bipartite.',),
            'postconditions': ('No edge joins two vertices of the same colour.',
                               'colours is the smallest proper colouring in lexicographic order.'),
            'failure': ("('reject', 'invalid-input') for malformed input; ('not-bipartite', None) when an odd "
                        'cycle or self-loop exists.'),
            'ties': 'The smallest vertex of each component gets colour 0.',
            'arithmetic': 'Integer indexing only.',
            'effects': PURE,
            'termination': 'Each vertex is queued at most once.',
            'resources': 'O(n + m) time and space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 33868 simple graphs on 0..6 vertices; all 820 sequences of 0..3 edges '
                                   'on 3 vertices over the 9 ordered pairs, including self-loops and repeats; '
                                   'five malformed inputs.'),
                   'case_count': 34693},
        'implementation': ('sources/bipartite_check.py', 'two_colouring'),
        'reference': ('references/bipartite_check.py', 'reference',
                      'Tries every 0/1 colouring in lexicographic order; no graph search.'),
        'mutants': (
            ('ignores-self-loops', 'Drops self-loops before colouring.'),
            ('alternating-start-colours', 'Starts every second component with colour 1.'),
            ('no-conflict-check', 'Never compares already coloured neighbours.'),
        ),
        'sources': ('J. Kleinberg, E. Tardos, Algorithm Design, Addison-Wesley, 2006, Section 3.4.',),
    },
    {
        'id': 'vertex-cover-branching',
        'title': 'Minimum vertex cover by bounded search tree',
        'summary': ('Finds the least size of a vertex cover by branching on the two ends of an uncovered '
                    'edge with a size budget, then decides vertices in increasing order to return the '
                    'lexicographically smallest minimum cover; an exact exponential solver for small graphs.'),
        'syllabus': ('adm2-16.3',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'ExponentialExactSolver', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of undirected (u, v) int pairs.',
            'outputs': "('ok', cover) with cover a sorted tuple of vertices.",
            'preconditions': ('n >= 0; endpoints in 0..n-1; no self-loops; repeats allowed.',),
            'postconditions': ('Every edge has an endpoint in cover, and no smaller cover exists.',
                               'cover is the smallest such tuple in lexicographic order.'),
            'failure': "('reject', 'invalid-input') for malformed input or a self-loop.",
            'ties': 'Among minimum covers the lexicographically smallest sorted tuple is returned.',
            'arithmetic': 'Integer indexing only.',
            'effects': PURE,
            'termination': ('Each branch adds a vertex to a budget-bounded set; at most n + k + 1 searches '
                            'for minimum size k.'),
            'resources': 'O(2^k * m) per search for minimum size k: exponential in k. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 33868 simple graphs on 0..6 vertices (edges u < v in increasing '
                                   'order); all 259 sequences of 0..3 edges on 3 vertices over the 6 ordered '
                                   'pairs u != v; five malformed inputs.'),
                   'case_count': 34132},
        'implementation': ('sources/vertex_cover.py', 'minimum_vertex_cover'),
        'reference': ('references/vertex_cover.py', 'reference',
                      'Scans subsets by increasing size in lexicographic order and returns the first cover; '
                      'no branching.'),
        'mutants': (
            ('greedy-first-endpoint', 'Takes the first endpoint of each uncovered edge without branching.'),
            ('prefers-exclusion', 'Leaves each vertex out whenever a minimum cover still exists, giving a '
             'different minimum cover.'),
        ),
        'sources': ('R. G. Downey, M. R. Fellows, Parameterized Complexity, Springer, 1999.',
                    'M. Cygan, F. V. Fomin, L. Kowalik, D. Lokshtanov, D. Marx, M. Pilipczuk, M. Pilipczuk, '
                    'S. Saurabh, Parameterized Algorithms, Springer, 2015, Section 3.1.'),
    },
    {
        'id': 'bron-kerbosch-maximal-cliques',
        'title': 'All maximal cliques by Bron-Kerbosch with pivoting',
        'summary': ('Lists every maximal clique of an undirected graph with the Bron-Kerbosch recursion, '
                    'branching only on candidates outside the neighbourhood of a pivot chosen to cover the '
                    'most candidates; the sorted list is canonical.'),
        'syllabus': ('adm2-16.1',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'ExponentialExactSolver',
                             'CombinatorialGeneration', 'PureFunction', 'Deterministic'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of undirected (u, v) int pairs.',
            'outputs': "('ok', cliques) with every maximal clique as a sorted tuple, the whole tuple sorted.",
            'preconditions': ('n >= 0; endpoints in 0..n-1; no self-loops; repeats allowed.',),
            'postconditions': ('Each listed set is a clique that no vertex can extend.',
                               'Every maximal clique is listed exactly once; for n = 0 the list is ((),).'),
            'failure': "('reject', 'invalid-input') for malformed input or a self-loop.",
            'ties': 'Not applicable: the sorted list of maximal cliques is unique.',
            'arithmetic': 'Integer set operations only.',
            'effects': PURE,
            'termination': 'Every recursive call removes a vertex from the candidate set it was given.',
            'resources': 'O(3^(n/3)) recursive calls in the worst case. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 33868 simple graphs on 0..6 vertices; all 259 sequences of 0..3 edges '
                                   'on 3 vertices over the 6 ordered pairs u != v; five malformed inputs.'),
                   'case_count': 34132},
        'implementation': ('sources/maximal_cliques.py', 'maximal_cliques'),
        'reference': ('references/maximal_cliques.py', 'reference',
                      'Tests every vertex subset for being a clique that no outside vertex extends; no '
                      'recursion.'),
        'mutants': (
            ('no-excluded-set', 'Drops the set of excluded vertices, reporting cliques that can still grow.'),
            ('branches-on-pivot-neighbours', "Branches on the pivot's neighbours instead of its "
             'non-neighbours, missing cliques.'),
        ),
        'sources': ('C. Bron, J. Kerbosch, Algorithm 457: Finding all cliques of an undirected graph, '
                    'Communications of the ACM 16(9), 1973.',
                    'E. Tomita, A. Tanaka, H. Takahashi, The worst-case time complexity for generating all '
                    'maximal cliques and computational experiments, Theoretical Computer Science 363(1), '
                    '2006.'),
    },
    {
        'id': 'chromatic-colouring-backtracking',
        'title': 'Minimum colouring by backtracking',
        'summary': ('Colours the vertices of an undirected graph with as few colours as possible by '
                    'backtracking over vertices in order with growing colour budgets, never opening more '
                    'than one new colour, which yields the lexicographically smallest minimum colouring.'),
        'syllabus': ('adm2-16.7',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'ExponentialExactSolver', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of undirected (u, v) int pairs.',
            'outputs': ("('ok', colours) with colours[v] in 0..k-1, where k, the number of colours used, is "
                        'the chromatic number.'),
            'preconditions': ('n >= 0; endpoints in 0..n-1; no self-loops; repeats allowed.',),
            'postconditions': ('No edge joins equal colours and no proper colouring uses fewer colours.',
                               'colours is the smallest such vector in lexicographic order.'),
            'failure': "('reject', 'invalid-input') for malformed input or a self-loop.",
            'ties': 'Among minimum colourings the lexicographically smallest colour vector is returned.',
            'arithmetic': 'Integer indexing only.',
            'effects': PURE,
            'termination': 'At most n + 1 colour budgets, each a finite backtracking search.',
            'resources': 'Exponential in n in the worst case. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 1100 simple graphs on 0..5 vertices; all 9949 graphs on 6 vertices with '
                                   'at most 6 edges; all 259 sequences of 0..3 edges on 3 vertices over the 6 '
                                   'ordered pairs u != v; five malformed inputs.'),
                   'case_count': 11313},
        'implementation': ('sources/chromatic_colouring.py', 'chromatic_colouring'),
        'reference': ('references/chromatic_colouring.py', 'reference',
                      'For k = 1, 2, ... tries every colour vector in lexicographic order; no pruning.'),
        'mutants': (
            ('first-fit-greedy', 'Gives each vertex the smallest free colour without backtracking.'),
            ('checks-previous-vertex-only', 'Checks conflicts only with the immediately preceding vertex.'),
        ),
        'sources': ('S. W. Golomb, L. D. Baumert, Backtrack programming, Journal of the ACM 12(4), 1965.',
                    'J. R. Brown, Chromatic scheduling and the chromatic number problem, Management Science '
                    '19(4), 1972.'),
    },
    {
        'id': 'held-karp-tsp',
        'title': 'Held-Karp shortest tour, smallest among least-cost tours',
        'summary': ('Finds a least-cost Hamiltonian cycle of a small directed graph with missing arcs by '
                    'dynamic programming over vertex subsets, then rebuilds the lexicographically smallest '
                    'least-cost tour from vertex 0, or reports that no tour exists.'),
        'syllabus': ('adm2-16.4', 'adm2-16.5'),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'WeightedGraphInput', 'ExactIntegerArithmetic',
                             'ExponentialExactSolver', 'PureFunction', 'Deterministic'),
        'contract': {
            'inputs': ('weights: a tuple of n rows of n entries; weights[u][v] is the int weight of arc u->v '
                       'or None for no arc; diagonal entries are None.'),
            'outputs': ("('ok', (cost, tour)) with tour starting at 0 and visiting each vertex once before "
                        "returning to 0; ('no-tour', None) when no Hamiltonian cycle exists."),
            'preconditions': ('n >= 1; the matrix is square with None on the diagonal.',),
            'postconditions': ('cost is the least total weight of a Hamiltonian cycle; n = 1 gives (0, (0,)).',),
            'failure': ("('reject', 'invalid-input') for malformed input; ('no-tour', None) when the arcs "
                        'admit no Hamiltonian cycle.'),
            'ties': 'Among least-cost tours from 0, the lexicographically smallest vertex sequence is returned.',
            'arithmetic': INTEGERS + ' None stands for a missing arc.',
            'effects': PURE,
            'termination': 'One pass over the 2^(n-1) subsets and n steps of reconstruction.',
            'resources': 'O(2^n * n^2) time and O(2^n * n) space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('n = 1; every n = 2 and n = 3 matrix with off-diagonal entries in '
                                   '{None,0,1,2} (16 and 4096); every n = 4 matrix with off-diagonal entries in '
                                   '{1,2} (4096) and in {None,1} (4096); five malformed inputs.'),
                   'case_count': 12310},
        'implementation': ('sources/held_karp.py', 'shortest_tour'),
        'reference': ('references/held_karp.py', 'reference',
                      'Tries every ordering of the other vertices in lexicographic order and keeps the first '
                      'cheapest; no subset table.'),
        'mutants': (
            ('largest-next-vertex', 'Rebuilds the tour preferring the largest next vertex that keeps the least cost.'),
            ('ignores-return-arc-weight', 'Treats the closing arc back to 0 as free.'),
            ('transposed-weights', 'Reads every arc weight in the opposite direction.'),
        ),
        'sources': ('M. Held, R. M. Karp, A dynamic programming approach to sequencing problems, Journal of '
                    'the Society for Industrial and Applied Mathematics 10(1), 1962.',
                    'R. Bellman, Dynamic programming treatment of the travelling salesman problem, Journal '
                    'of the ACM 9(1), 1962.'),
    },
    {
        'id': 'kmp-string-matching',
        'title': 'Knuth-Morris-Pratt matching of all occurrences',
        'summary': ('Reports every start position of a pattern in a text, overlaps included, using the '
                    "pattern's border table so that the scan never moves back in the text; an empty pattern "
                    'occurs at every position.'),
        'syllabus': ('adm2-18.3',),
        'ontology_classes': ('AlgorithmFamily', 'StringInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': 'text: str; pattern: str.',
            'outputs': ("('ok', positions) with every i, increasing, such that text[i:i+len(pattern)] == "
                        'pattern.'),
            'preconditions': ('Both arguments are str.',),
            'postconditions': ('Overlapping occurrences are all reported.',
                               'An empty pattern gives every index 0..len(text).'),
            'failure': "('reject', 'invalid-input') when either argument is not a str.",
            'ties': 'Not applicable: the set of positions is unique.',
            'arithmetic': 'Character comparisons and integer indexing only.',
            'effects': PURE,
            'termination': 'Each fallback strictly shortens the matched prefix, which grows by at most one per character.',
            'resources': 'O(len(text) + len(pattern)) character comparisons. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every text over {a,b} of length 0..8 with every pattern over {a,b} of '
                                   'length 0..5 (32193); every text over {a,b,c} of length 0..5 with every '
                                   'pattern over {a,b,c} of length 1..3 (14196); every text over {a,b} of '
                                   'length 10 with every pattern over {a,b} of length 6 (65536), the smallest '
                                   'size at which a border table without fallback fails; three malformed '
                                   'inputs.'),
                   'case_count': 111928},
        'implementation': ('sources/kmp.py', 'occurrences'),
        'reference': ('references/kmp.py', 'reference',
                      'Compares the text slice at every start index with the pattern.'),
        'mutants': (
            ('restart-after-match', 'Restarts from an empty match after each occurrence, losing overlaps.'),
            ('border-without-fallback', 'Builds the border table without following shorter borders on a '
             'mismatch.'),
            ('empty-pattern-never-occurs', 'Reports no occurrence of the empty pattern.'),
        ),
        'sources': ('D. E. Knuth, J. H. Morris, V. R. Pratt, Fast pattern matching in strings, SIAM Journal '
                    'on Computing 6(2), 1977.',),
    },
    {
        'id': 'longest-increasing-subsequence',
        'title': 'Longest strictly increasing subsequence by patience sorting',
        'summary': ('Computes, for every position of an integer tuple, the length of the longest strictly '
                    'increasing subsequence ending there, and the overall maximum, by keeping the smallest '
                    'tail for each length and placing values with binary search.'),
        'syllabus': ('adm2-18.8',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'PureFunction', 'Deterministic',
                             'PolynomialTime'),
        'contract': {
            'inputs': 'values: a tuple of int.',
            'outputs': ("('ok', (length, ending)) with ending[i] the length of the longest strictly "
                        'increasing subsequence ending at position i, and length the maximum (0 if empty).'),
            'preconditions': ('values is a tuple of int.',),
            'postconditions': ('Equal values never extend each other (strictly increasing).',),
            'failure': "('reject', 'invalid-input') for malformed input.",
            'ties': 'Not applicable: only lengths are reported, which are unique.',
            'arithmetic': COMPARISONS,
            'effects': PURE,
            'termination': 'One binary search per value.',
            'resources': 'O(n log n) comparisons and O(n) space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 5461 tuples of length 0..6 over {0,1,2,3}; all 5040 permutations of '
                                   '(0,...,6); three malformed inputs.'),
                   'case_count': 10504},
        'implementation': ('sources/increasing_subsequence.py', 'increasing_subsequence'),
        'reference': ('references/increasing_subsequence.py', 'reference',
                      'Checks every subset of positions for being strictly increasing; no binary search.'),
        'mutants': (
            ('non-strict', 'Lets equal values extend a subsequence.'),
            ('search-skips-last-tail', 'The binary search never lands after the last tail.'),
        ),
        'sources': ('C. Schensted, Longest increasing and decreasing subsequences, Canadian Journal of '
                    'Mathematics 13, 1961.',
                    'M. L. Fredman, On computing the length of longest increasing subsequences, Discrete '
                    'Mathematics 11(1), 1975.'),
    },
    {
        'id': 'longest-common-substring',
        'title': 'Longest common substring with the first occurrence',
        'summary': ('Finds the longest string occurring contiguously in two strings, and the smallest pair '
                    'of start positions where it occurs, with the quadratic table of common suffix lengths.'),
        'syllabus': ('adm2-18.8',),
        'ontology_classes': ('AlgorithmFamily', 'StringInput', 'PreservesOriginalIndex', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'first: str; second: str.',
            'outputs': ("('ok', (length, i, j)) with first[i:i+length] == second[j:j+length] for the greatest "
                        'such length.'),
            'preconditions': ('Both arguments are str.',),
            'postconditions': ('(i, j) is the smallest pair of starts in lexicographic order for that length.',
                               'If no character is shared the result is (0, 0, 0).'),
            'failure': "('reject', 'invalid-input') when either argument is not a str.",
            'ties': 'Equal-length occurrences resolve to the smallest i, then the smallest j.',
            'arithmetic': 'Character comparisons and integer counting only.',
            'effects': PURE,
            'termination': 'Two nested loops over the string lengths.',
            'resources': 'O(len(first) * len(second)) time, O(len(second)) space. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every pair of strings over {a,b} of length 0..5 (3969) and over {a,b,c} of '
                                   'length 0..4 (14641); two malformed inputs.'),
                   'case_count': 18612},
        'implementation': ('sources/common_substring.py', 'longest_common_substring'),
        'reference': ('references/common_substring.py', 'reference',
                      'Tries lengths from longest down and start pairs in lexicographic order, comparing '
                      'slices; no table.'),
        'mutants': (
            ('keeps-last-occurrence', 'A later occurrence of equal length replaces the first.'),
            ('subsequence-recurrence', 'Carries lengths across mismatches as for subsequences.'),
        ),
        'sources': ('D. Gusfield, Algorithms on Strings, Trees, and Sequences, Cambridge University Press, '
                    '1997, Section 7.4.',),
    },
    {
        'id': 'suffix-array-doubling',
        'title': 'Suffix array by prefix doubling',
        'summary': ('Sorts all suffixes of a string by ranking prefixes of doubling length, refining each '
                    'round from pairs of ranks of the previous round until all ranks differ; the end of the '
                    'string ranks below every character.'),
        'syllabus': ('adm2-12.3',),
        'ontology_classes': ('AlgorithmFamily', 'StringInput', 'PreservesOriginalIndex', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'text: str.',
            'outputs': "('ok', order) with the start positions of all suffixes in increasing lexicographic order.",
            'preconditions': ('text is a str.',),
            'postconditions': ('text[order[k]:] < text[order[k+1]:] for every k; a proper prefix sorts first.',),
            'failure': "('reject', 'invalid-input') when text is not a str.",
            'ties': 'Not applicable: distinct suffixes never compare equal.',
            'arithmetic': 'Integer ranks and character code points only.',
            'effects': PURE,
            'termination': 'At most about log2(n) + 1 rounds; ranks become distinct once the prefix length reaches n.',
            'resources': 'O(n log^2 n) with a comparison sort per round. ' + CHECK_LIMIT,
        },
        'domain': {'description': 'All 9841 strings over {a,b,c} of length 0..8; three malformed inputs.',
                   'case_count': 9844},
        'implementation': ('sources/suffix_array.py', 'suffix_array'),
        'reference': ('references/suffix_array.py', 'reference',
                      'Sorts start positions by the suffix strings themselves with sorted().'),
        'mutants': (
            ('end-ranks-last', 'Ranks the end of the string above every character.'),
            ('stops-after-two-rounds', 'Stops after two rounds even when ranks still tie.'),
        ),
        'sources': ('U. Manber, G. Myers, Suffix arrays: a new method for on-line string searches, SIAM '
                    'Journal on Computing 22(5), 1993.',
                    'R. M. Karp, R. E. Miller, A. L. Rosenberg, Rapid identification of repeated patterns '
                    'in strings, trees and arrays, Proceedings of the 4th ACM Symposium on Theory of '
                    'Computing, 1972.'),
    },
    {
        'id': 'monotone-chain-convex-hull',
        'title': 'Convex hull by monotone chain',
        'summary': ('Computes the corner points of the convex hull of integer points in counterclockwise '
                    'order by building lower and upper chains over the sorted distinct points with exact '
                    'orientation tests, dropping points that lie along hull edges.'),
        'syllabus': ('adm2-17.2', 'adm2-17.1'),
        'ontology_classes': ('AlgorithmFamily', 'GeometryInput', 'ExactIntegerArithmetic', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'points: a tuple of (x, y) int pairs; repeats allowed.',
            'outputs': ("('ok', hull) with the corner points in counterclockwise order from the smallest "
                        'point in (x, y) order.'),
            'preconditions': ('points is a tuple of int pairs.',),
            'postconditions': ('Every input point lies in the closed hull; no listed point lies on the segment '
                               'between two others.',
                               'Degenerate cases: () for no points, (p,) for one distinct point, the two '
                               'extreme points (smaller first) when all distinct points are collinear.'),
            'failure': "('reject', 'invalid-input') for malformed input.",
            'ties': 'Repeated points count once; collinear boundary points are not corners.',
            'arithmetic': INTEGERS + ' Orientation is the sign of an integer cross product.',
            'effects': PURE,
            'termination': 'Each point is pushed and popped at most once per chain.',
            'resources': 'O(n log n) for sorting plus O(n) chain work. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 512 subsets of the grid {0,1,2}^2 (sorted); all 7381 sequences of 0..4 '
                                   'points of that grid with repeats in any order; all 6885 subsets of at most '
                                   '5 points of the grid {0,1,2,3}^2; four malformed inputs.'),
                   'case_count': 14782},
        'implementation': ('sources/convex_hull.py', 'convex_hull'),
        'reference': ('references/convex_hull.py', 'reference',
                      'Keeps points lying on no segment or triangle of other points, ordered by exact slope '
                      'as a Fraction; no chains.'),
        'mutants': (
            ('keeps-collinear-points', 'Keeps points that lie along a hull edge.'),
            ('clockwise-order', 'Lists the corners clockwise.'),
            ('repeated-points-kept', 'Does not remove repeated points.'),
        ),
        'sources': ('A. M. Andrew, Another efficient algorithm for convex hulls in two dimensions, '
                    'Information Processing Letters 9(5), 1979.',),
    },
    {
        'id': 'segment-intersection-test',
        'title': 'Closed segment intersection by orientation tests',
        'summary': ('Decides whether two closed integer segments share a point, including touching, '
                    'collinear overlap and single-point segments, from the signs of four orientation tests '
                    'and bounding-box checks for collinear endpoints.'),
        'syllabus': ('adm2-17.8', 'adm2-17.1'),
        'ontology_classes': ('AlgorithmFamily', 'GeometryInput', 'ExactIntegerArithmetic', 'BooleanResult',
                             'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'p1, p2, q1, q2: (x, y) int pairs; the segments are [p1, p2] and [q1, q2].',
            'outputs': "('ok', True) when the closed segments share at least one point, else ('ok', False).",
            'preconditions': ('All four arguments are int pairs; a segment may be a single point.',),
            'postconditions': ('Touching at an endpoint and collinear overlap both count as intersecting.',),
            'failure': "('reject', 'invalid-input') for malformed input.",
            'ties': 'Not applicable: the result is one boolean.',
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'A fixed number of arithmetic tests.',
            'resources': 'Constant time. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every choice of the four endpoints from the 4x3 grid {0,1,2,3} x {0,1,2} '
                                   '(12^4 = 20736 cases); three malformed inputs.'),
                   'case_count': 20739},
        'implementation': ('sources/segment_intersection.py', 'segments_intersect'),
        'reference': ('references/segment_intersection.py', 'reference',
                      'Endpoint-on-segment tests by cross and dot products, else exact rational line '
                      'parameters; no orientation signs or boxes.'),
        'mutants': (
            ('touching-not-counted', 'Counts only proper crossings.'),
            ('one-sided-straddle', 'Checks only whether the first segment straddles the second line.'),
            ('box-checks-x-only', 'The collinear containment test compares x coordinates only.'),
        ),
        'sources': ('T. H. Cormen, C. E. Leiserson, R. L. Rivest, C. Stein, Introduction to Algorithms, '
                    '3rd ed., MIT Press, 2009, Section 33.1.',),
    },
    {
        'id': 'winding-number-point-location',
        'title': 'Point in polygon by winding number',
        'summary': ('Locates an integer point against a closed polygonal chain, which may self-intersect, as '
                    'on the boundary, inside (nonzero winding number) or outside, using half-open crossing '
                    'rules and exact orientation tests.'),
        'syllabus': ('adm2-17.7', 'adm2-17.1'),
        'ontology_classes': ('AlgorithmFamily', 'GeometryInput', 'ExactIntegerArithmetic', 'PureFunction',
                             'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'polygon: a tuple of at least 3 (x, y) int vertices, closed implicitly; point: an int pair.',
            'outputs': "('ok', 'boundary' | 'inside' | 'outside').",
            'preconditions': ('At least 3 vertices; repeated vertices and self-intersections are allowed.',),
            'postconditions': ("'boundary' exactly when the point lies on some closed edge; otherwise 'inside' "
                               'exactly when the winding number around the point is nonzero.',),
            'failure': "('reject', 'invalid-input') for malformed input or fewer than 3 vertices.",
            'ties': 'Boundary takes precedence over the winding number.',
            'arithmetic': INTEGERS,
            'effects': PURE,
            'termination': 'One pass over the edges.',
            'resources': 'O(number of vertices). ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every sequence of 3 vertices from the grid {0,2,4}^2 (729) and every '
                                   'sequence of 4 distinct vertices from it (3024), each located against every '
                                   'point of {0,...,4}^2 (25): 93825 cases; four malformed inputs.'),
                   'case_count': 93829},
        'implementation': ('sources/point_in_polygon.py', 'locate'),
        'reference': ('references/point_in_polygon.py', 'reference',
                      'Edge containment by cross and dot products, then quarter turns summed over quadrant '
                      'changes; no crossing rules.'),
        'mutants': (
            ('misses-horizontal-boundary', 'Never reports a point on a horizontal edge as boundary.'),
            ('closed-crossing-rule', 'Uses closed vertical ranges, counting a crossing at a vertex twice.'),
            ('ignores-edge-direction', 'Counts every crossing as +1, which is wrong for points with two '
             'crossings.'),
        ),
        'sources': ('K. Hormann, A. Agathos, The point in polygon problem for arbitrary polygons, '
                    'Computational Geometry 20(3), 2001.',
                    "J. O'Rourke, Computational Geometry in C, 2nd ed., Cambridge University Press, 1998, "
                    'Section 7.4.'),
    },
    {
        'id': 'kd-tree-nearest-neighbour',
        'title': 'Nearest neighbour by a two-dimensional k-d tree',
        'summary': ('Finds the integer point closest to a query with a k-d tree of median splits on '
                    'alternating axes and a branch-and-bound search; equally close points resolve to the '
                    'smallest input position, so pruning keeps ties.'),
        'syllabus': ('adm2-12.6', 'adm2-17.5'),
        'ontology_classes': ('AlgorithmFamily', 'GeometryInput', 'ExactIntegerArithmetic',
                             'PreservesOriginalIndex', 'PureFunction', 'Deterministic', 'PolynomialTime'),
        'contract': {
            'inputs': 'points: a nonempty tuple of (x, y) int pairs; query: an (x, y) int pair.',
            'outputs': "('ok', index) with the position in points of a nearest point.",
            'preconditions': ('points is nonempty; repeats allowed.',),
            'postconditions': ('No point is strictly closer in squared Euclidean distance.',),
            'failure': "('reject', 'invalid-input') for malformed or empty input.",
            'ties': 'Among equally close points the smallest position is returned.',
            'arithmetic': INTEGERS + ' Distances are compared squared.',
            'effects': PURE,
            'termination': 'Each tree node is visited at most once per query.',
            'resources': 'O(n log^2 n) to build with sorting; search visits O(n) nodes in the worst case. '
                         + CHECK_LIMIT,
        },
        'domain': {'description': ('Every sequence of 1..4 points of the grid {0,1,2}^2 with repeats in any '
                                   'order (7380), with every query point of that grid (9): 66420 cases; four '
                                   'malformed inputs.'),
                   'case_count': 66424},
        'implementation': ('sources/kd_tree.py', 'nearest_neighbour'),
        'reference': ('references/kd_tree.py', 'reference',
                      'Scans every point for the least (squared distance, position); no tree.'),
        'mutants': (
            ('prunes-equal-distance', 'Prunes a far side at equal distance, losing smaller-position ties.'),
            ('never-visits-far-side', 'Never searches the far side of a split.'),
        ),
        'sources': ('J. L. Bentley, Multidimensional binary search trees used for associative searching, '
                    'Communications of the ACM 18(9), 1975.',
                    'J. H. Friedman, J. L. Bentley, R. A. Finkel, An algorithm for finding best matches in '
                    'logarithmic expected time, ACM Transactions on Mathematical Software 3(3), 1977.'),
    },
    {
        'id': 'exact-set-cover',
        'title': 'Minimum set cover by exact branching',
        'summary': ('Finds a smallest collection of given sets whose union is the universe by branching on '
                    'the sets that contain the smallest uncovered element, then returns the '
                    'lexicographically smallest minimum choice of positions or reports infeasibility.'),
        'syllabus': ('adm2-18.1',),
        'ontology_classes': ('AlgorithmFamily', 'SetInput', 'ExponentialExactSolver', 'PreservesOriginalIndex',
                             'PureFunction', 'Deterministic'),
        'contract': {
            'inputs': 'universe: int u naming elements 0..u-1; sets: a tuple of strictly increasing int tuples.',
            'outputs': ("('ok', positions) with the sorted positions of a minimum cover; ('infeasible', None) "
                        'when the union of all sets misses an element.'),
            'preconditions': ('u >= 0; every element lies in 0..u-1; each set is strictly increasing.',),
            'postconditions': ('The chosen sets cover the universe and no fewer sets do; u = 0 gives ().',
                               'positions is the smallest such tuple in lexicographic order.'),
            'failure': ("('reject', 'invalid-input') for malformed input; ('infeasible', None) when no cover "
                        'exists.'),
            'ties': 'Among minimum covers the lexicographically smallest tuple of positions is returned.',
            'arithmetic': 'Integer bitmask operations only.',
            'effects': PURE,
            'termination': 'Each branch adds a set under a decreasing budget.',
            'resources': 'Exponential in the cover size in the worst case. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('For universe sizes 0..3, every sequence of 0..4 sets, each any subset of the '
                                   'universe (5058); for universe size 4, every sequence of 0..3 subsets '
                                   '(4369); seven malformed inputs.'),
                   'case_count': 9434},
        'implementation': ('sources/set_cover.py', 'minimum_set_cover'),
        'reference': ('references/set_cover.py', 'reference',
                      'Scans position subsets by increasing size in lexicographic order and returns the '
                      'first cover; no branching.'),
        'mutants': (
            ('greedy-largest-set', 'Repeatedly takes the set covering most new elements; not exact.'),
            ('prefers-later-positions', 'Chooses the largest feasible positions first.'),
            ('infeasible-reported-empty', 'Reports an uncoverable universe as covered by no sets.'),
        ),
        'sources': ('R. M. Karp, Reducibility among combinatorial problems, in Complexity of Computer '
                    'Computations, Plenum Press, 1972.',
                    'F. V. Fomin, D. Kratsch, Exact Exponential Algorithms, Springer, 2010.'),
    },
    {
        'id': 'maximum-independent-set',
        'title': 'Maximum independent set by branch and reduce',
        'summary': ('Finds the largest size of a set of pairwise non-adjacent vertices by taking vertices '
                    'of degree at most one and otherwise branching on a vertex of largest degree, then '
                    'decides vertices in increasing order to return the lexicographically smallest '
                    'maximum set.'),
        'syllabus': ('adm2-16.2',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'ExponentialExactSolver', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of undirected (u, v) int pairs.',
            'outputs': "('ok', chosen) with chosen a sorted tuple of vertices.",
            'preconditions': ('n >= 0; endpoints in 0..n-1; no self-loops; repeats allowed.',),
            'postconditions': ('No edge has both ends in chosen, and no larger such set exists.',
                               'chosen is the smallest such tuple in lexicographic order.'),
            'failure': "('reject', 'invalid-input') for malformed input or a self-loop.",
            'ties': 'Among maximum independent sets the lexicographically smallest sorted tuple is returned.',
            'arithmetic': 'Integer set operations only.',
            'effects': PURE,
            'termination': ('Every branch or reduction removes at least one vertex from the remaining set; '
                            'the self-reduction makes at most n + 1 searches.'),
            'resources': 'Exponential in n in the worst case. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 33868 simple graphs on 0..6 vertices (edges u < v in increasing '
                                   'order); all 259 sequences of 0..3 edges on 3 vertices over the 6 ordered '
                                   'pairs u != v; five malformed inputs.'),
                   'case_count': 34132},
        'implementation': ('sources/independent_set.py', 'maximum_independent_set'),
        'reference': ('references/independent_set.py', 'reference',
                      'Scans subsets by decreasing size in lexicographic order and returns the first '
                      'independent one; no branching or reduction rules.'),
        'mutants': (
            ('greedy-least-degree', 'Takes a vertex of least remaining degree and drops its neighbours, '
             'without branching; on the domain it also misses the largest size.'),
            ('takes-degree-two', 'Also takes vertices of degree two without branching, which is not '
             'always safe.'),
            ('branch-keeps-neighbours', 'The branch that takes a vertex forgets to remove its neighbours.'),
        ),
        'sources': ('R. E. Tarjan, A. E. Trojanowski, Finding a maximum independent set, SIAM Journal on '
                    'Computing 6(3), 1977.',
                    'F. V. Fomin, D. Kratsch, Exact Exponential Algorithms, Springer, 2010, Chapter 1.'),
    },
    {
        'id': 'edge-colouring-backtracking',
        'title': 'Minimum edge colouring by backtracking',
        'summary': ('Colours the edges of an undirected graph so that edges sharing an endpoint differ, '
                    'with as few colours as possible, by backtracking over edges in order with budgets '
                    'from the largest degree upwards; returns the lexicographically smallest such '
                    'colouring.'),
        'syllabus': ('adm2-16.8',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'ExponentialExactSolver', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of undirected (u, v) int pairs.',
            'outputs': ("('ok', colouring) with one (u, v, colour) triple per distinct edge, u < v, in "
                        'increasing order of (u, v); colours are 0..k-1 where k is the chromatic index.'),
            'preconditions': ('n >= 0; endpoints in 0..n-1; no self-loops; repeats and either orientation '
                              'name one edge.',),
            'postconditions': ('Edges sharing an endpoint have different colours, and no proper edge '
                               'colouring uses fewer colours.',
                               'The colour sequence is the smallest such sequence in lexicographic order.'),
            'failure': "('reject', 'invalid-input') for malformed input or a self-loop.",
            'ties': 'Among minimum edge colourings the lexicographically smallest colour sequence is returned.',
            'arithmetic': 'Integer indexing only.',
            'effects': PURE,
            'termination': ('Each budget is a finite search; the largest degree plus one always succeeds '
                            "(Vizing's theorem), so at most two budgets are tried."),
            'resources': 'Exponential in the number of edges in the worst case. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 1100 simple graphs on 0..5 vertices; all 4944 graphs on 6 vertices '
                                   'with at most 5 edges; all 259 sequences of 0..3 edges on 3 vertices over '
                                   'the 6 ordered pairs u != v; five malformed inputs.'),
                   'case_count': 6308},
        'implementation': ('sources/edge_colouring.py', 'edge_colouring'),
        'reference': ('references/edge_colouring.py', 'reference',
                      'For k = 0, 1, ... tries every colour vector over the edges in lexicographic order; '
                      'no degree bound or pruning.'),
        'mutants': (
            ('first-fit-greedy', 'Gives each edge the smallest free colour without backtracking, so it can '
             'use more colours than needed.'),
            ('clash-on-first-endpoint', 'Treats edges as clashing only when they share their smaller '
             'endpoint.'),
            ('colours-in-input-order', 'Colours edges in order of first appearance instead of increasing '
             'order.'),
        ),
        'sources': ('S. W. Golomb, L. D. Baumert, Backtrack programming, Journal of the ACM 12(4), 1965.',
                    'V. G. Vizing, On an estimate of the chromatic class of a p-graph, Diskretnyi Analiz 3, '
                    '1964.'),
    },
    {
        'id': 'graph-isomorphism-refinement',
        'title': 'Graph isomorphism by colour refinement and backtracking',
        'summary': ('Decides whether two graphs on the same vertices are isomorphic by refining a shared '
                    'vertex colouring and then backtracking only over same-coloured targets; returns the '
                    'lexicographically smallest isomorphism or reports that none exists.'),
        'syllabus': ('adm2-16.9',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'ExponentialExactSolver', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'n: int; first, second: tuples of undirected (u, v) int pairs.',
            'outputs': ("('ok', image) with image[v] the vertex of second matched to v; ('not-isomorphic', "
                        'None) when no isomorphism exists.'),
            'preconditions': ('n >= 0; endpoints in 0..n-1; no self-loops; repeats and either orientation '
                              'name one edge.',),
            'postconditions': ('image is a permutation of 0..n-1 and {u, v} is an edge of first exactly '
                               'when {image[u], image[v]} is an edge of second.',
                               'image is the smallest such permutation in lexicographic order.'),
            'failure': ("('reject', 'invalid-input') for malformed input or a self-loop; ('not-isomorphic', "
                        'None) when the graphs differ.'),
            'ties': 'Among isomorphisms the lexicographically smallest image tuple is returned.',
            'arithmetic': 'Integer indexing and sorting only.',
            'effects': PURE,
            'termination': ('Each refinement round either adds a colour or stops, at most 2n rounds; the '
                            'search extends the map by one vertex per level.'),
            'resources': 'Exponential in n in the worst case. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every ordered pair of simple graphs on the same 0..4 vertices (4166); for '
                                   'each of the 1024 simple graphs on 5 vertices, three partners: its image '
                                   'under a rotation, under a reflection, and the graph with pairs (0,1) and '
                                   '(2,3) toggled (3072); every pair of sequences of 0..2 edges on 3 '
                                   'vertices over the 6 ordered pairs u != v (1849); six malformed inputs.'),
                   'case_count': 9093},
        'implementation': ('sources/graph_isomorphism.py', 'isomorphism'),
        'reference': ('references/graph_isomorphism.py', 'reference',
                      'Tries every permutation in lexicographic order and compares mapped edge sets; no '
                      'colouring or pruning.'),
        'mutants': (
            ('skips-adjacency-check', 'Returns the first colour-respecting bijection without checking '
             'edges.'),
            ('unsorted-neighbour-colours', 'Refines by neighbour colours in vertex order, which is not '
             'invariant under relabelling, so isomorphic graphs can be rejected.'),
            ('returns-inverse-map', 'Returns the map from second to first instead.'),
        ),
        'sources': ('B. Weisfeiler, A. A. Leman, The reduction of a graph to canonical form and the algebra '
                    'which appears therein, Nauchno-Technicheskaya Informatsia 2(9), 1968.',
                    'R. C. Read, D. G. Corneil, The graph isomorphism disease, Journal of Graph Theory 1(4), '
                    '1977.',
                    'B. D. McKay, A. Piperno, Practical graph isomorphism, II, Journal of Symbolic '
                    'Computation 60, 2014.'),
    },
    {
        'id': 'feedback-vertex-set-branching',
        'title': 'Minimum feedback vertex set by branching on cycles',
        'summary': ('Finds the least number of vertices whose removal leaves an undirected graph without '
                    'cycles by setting aside vertices of degree at most one and branching over the '
                    'vertices of a found cycle, then returns the lexicographically smallest minimum set.'),
        'syllabus': ('adm2-16.11',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'ExponentialExactSolver', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of undirected (u, v) int pairs.',
            'outputs': "('ok', removed) with removed a sorted tuple of vertices.",
            'preconditions': ('n >= 0; endpoints in 0..n-1; no self-loops; repeats and either orientation '
                              'name one edge, so the graph is simple.',),
            'postconditions': ('Removing removed leaves a forest, and no smaller set does.',
                               'removed is the smallest such tuple in lexicographic order.'),
            'failure': "('reject', 'invalid-input') for malformed input or a self-loop.",
            'ties': 'Among minimum feedback vertex sets the lexicographically smallest sorted tuple is returned.',
            'arithmetic': 'Integer set operations only.',
            'effects': PURE,
            'termination': ('Each branch removes a vertex under a decreasing budget; the cycle walk visits a '
                            'new vertex at every step until it closes.'),
            'resources': ('At most n^k branches per search for minimum size k, since a cycle has at most n '
                          'vertices: exponential in k. ') + CHECK_LIMIT,
        },
        'domain': {'description': ('All 33868 simple graphs on 0..6 vertices (edges u < v in increasing '
                                   'order); all 259 sequences of 0..3 edges on 3 vertices over the 6 ordered '
                                   'pairs u != v; five malformed inputs.'),
                   'case_count': 34132},
        'implementation': ('sources/feedback_vertex_set.py', 'minimum_feedback_vertex_set'),
        'reference': ('references/feedback_vertex_set.py', 'reference',
                      'Scans subsets by increasing size in lexicographic order and tests the rest for being '
                      'a forest by counting edges and components; no cycle search.'),
        'mutants': (
            ('branches-on-one-cycle-vertex', 'Tries only the first allowed vertex of each found cycle.'),
            ('sets-aside-degree-two', 'Also sets aside vertices of degree two, which can lie on cycles.'),
            ('greedy-largest-degree', 'Removes a vertex of largest degree while a cycle remains; on the '
             'domain it also misses the least size.'),
        ),
        'sources': ('R. G. Downey, M. R. Fellows, Parameterized Complexity, Springer, 1999.',
                    'M. Cygan, F. V. Fomin, L. Kowalik, D. Lokshtanov, D. Marx, M. Pilipczuk, M. Pilipczuk, '
                    'S. Saurabh, Parameterized Algorithms, Springer, 2015, Chapter 3.'),
    },
    {
        'id': 'minimum-bisection-branch-and-bound',
        'title': 'Minimum bisection by branch and bound',
        'summary': ('Splits the vertices of an undirected graph into halves of sizes floor(n/2) and '
                    'ceil(n/2) cutting as few edges as possible, by assigning vertices in order with a '
                    'lower bound on the cut; returns the least cut with the lexicographically smallest '
                    'smaller half.'),
        'syllabus': ('adm2-16.6',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'ExponentialExactSolver', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'n: int; edges: a tuple of undirected (u, v) int pairs.',
            'outputs': ("('ok', (cut, side)) with side a sorted tuple of floor(n/2) vertices and cut the "
                        'number of distinct edges with exactly one end in side.'),
            'preconditions': ('n >= 0; endpoints in 0..n-1; no self-loops; repeats and either orientation '
                              'name one edge.',),
            'postconditions': ('No side of floor(n/2) vertices cuts fewer edges.',
                               'side is the smallest such tuple in lexicographic order.'),
            'failure': "('reject', 'invalid-input') for malformed input or a self-loop.",
            'ties': 'Among least cuts the lexicographically smallest side is returned.',
            'arithmetic': 'Integer bit-mask operations and counts only.',
            'effects': PURE,
            'termination': 'The search tree has depth n and two children per node.',
            'resources': 'O(2^n * n) time in the worst case. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('All 33868 simple graphs on 0..6 vertices (edges u < v in increasing '
                                   'order); all 259 sequences of 0..3 edges on 3 vertices over the 6 ordered '
                                   'pairs u != v; five malformed inputs.'),
                   'case_count': 34132},
        'implementation': ('sources/graph_bisection.py', 'minimum_bisection'),
        'reference': ('references/graph_bisection.py', 'reference',
                      'Scans every choice of floor(n/2) vertices in lexicographic order and keeps the first '
                      'least cut; no bound.'),
        'mutants': (
            ('keeps-last-least-cut', 'Replaces the best side on equal cuts, returning the largest side in '
             'lexicographic order.'),
            ('other-side-unbounded', 'Never limits the size of the other side, so side may end smaller.'),
            ('bound-takes-larger-count', 'The bound counts the larger of each vertex\'s two edge counts, '
             'which can abandon the least cut.'),
        ),
        'sources': ('A. H. Land, A. G. Doig, An automatic method of solving discrete programming problems, '
                    'Econometrica 28(3), 1960.',
                    'M. R. Garey, D. S. Johnson, L. Stockmeyer, Some simplified NP-complete graph problems, '
                    'Theoretical Computer Science 1(3), 1976.'),
    },
    {
        'id': 'maximum-set-packing',
        'title': 'Maximum set packing by memoized branching',
        'summary': ('Chooses as many pairwise disjoint sets as possible from a sequence of sets by a '
                    'memoized take-or-skip recursion over positions and used elements, preferring to take '
                    'on ties; returns the lexicographically smallest maximum choice of positions.'),
        'syllabus': ('adm2-18.2',),
        'ontology_classes': ('AlgorithmFamily', 'SetInput', 'ExponentialExactSolver', 'PreservesOriginalIndex',
                             'PureFunction', 'Deterministic'),
        'contract': {
            'inputs': 'universe: int u naming elements 0..u-1; sets: a tuple of strictly increasing int tuples.',
            'outputs': "('ok', positions) with the sorted positions of a maximum packing.",
            'preconditions': ('u >= 0; every element lies in 0..u-1; each set is strictly increasing.',),
            'postconditions': ('The chosen sets are pairwise disjoint and no larger choice is; an empty set '
                               'is disjoint from every set.',
                               'positions is the smallest such tuple in lexicographic order.'),
            'failure': "('reject', 'invalid-input') for malformed input.",
            'ties': 'Among maximum packings the lexicographically smallest tuple of positions is returned.',
            'arithmetic': 'Integer bit-mask operations only.',
            'effects': PURE,
            'termination': 'Each call moves to the next position; results are memoized per call.',
            'resources': 'O(m * 2^u) memo entries for m sets over u elements. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('For universe sizes 0..3, every sequence of 0..5 sets, each any subset of the '
                                   'universe (38883); for universe size 4, every sequence of 0..3 subsets '
                                   '(4369); seven malformed inputs.'),
                   'case_count': 43259},
        'implementation': ('sources/set_packing.py', 'maximum_set_packing'),
        'reference': ('references/set_packing.py', 'reference',
                      'Scans position subsets by decreasing size in lexicographic order and returns the first '
                      'pairwise disjoint one; no memoization or bit masks.'),
        'mutants': (
            ('greedy-smallest-sets', 'Takes sets in order of size when they fit; on the domain it also misses '
             'the largest packing.'),
            ('checks-last-taken-only', 'Checks a set only against the most recently taken set.'),
            ('skips-on-ties', 'Prefers skipping when both choices give equal sizes, returning a larger '
             'tuple in lexicographic order.'),
        ),
        'sources': ('R. M. Karp, Reducibility among combinatorial problems, in Complexity of Computer '
                    'Computations, Plenum Press, 1972.',
                    'F. V. Fomin, D. Kratsch, Exact Exponential Algorithms, Springer, 2010.'),
    },
    {
        'id': 'shortest-common-superstring',
        'title': 'Shortest common superstring by dynamic programming over orders',
        'summary': ('Finds a shortest string containing every given string by dropping contained strings '
                    'and merging the rest with largest overlaps in every order through a dynamic programme '
                    'over subsets; returns the lexicographically smallest shortest superstring.'),
        'syllabus': ('adm2-18.9',),
        'ontology_classes': ('AlgorithmFamily', 'StringInput', 'ExponentialExactSolver', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': 'strings: a tuple of str.',
            'outputs': "('ok', text) with text a shortest string containing every input as a substring.",
            'preconditions': ('strings is a tuple whose elements are exactly of type str.',),
            'postconditions': ('Every input string occurs in text as a contiguous substring, and no shorter '
                               "string has this property; () and ('',) give ''.",
                               'text is the smallest such string in Python string order.'),
            'failure': "('reject', 'invalid-input') for malformed input.",
            'ties': 'Among shortest superstrings the smallest in Python string order is returned.',
            'arithmetic': 'String comparison and slicing only.',
            'effects': PURE,
            'termination': 'One pass over subsets in increasing order, each extended by strings not in it.',
            'resources': 'O(2^m * m^2) merges of strings for m strings after the containment pass. '
                         + CHECK_LIMIT,
        },
        'domain': {'description': ('Every tuple of 0..3 strings over {a, b} of length 0..3 (3616); every tuple '
                                   'of 4 strings over {a, b} of length 1..3 (38416); every pair of strings over '
                                   '{a, b, c} of length 1..3 containing a c (1325); five malformed inputs.'),
                   'case_count': 43362},
        'implementation': ('sources/common_superstring.py', 'shortest_common_superstring'),
        'reference': ('references/common_superstring.py', 'reference',
                      'Enumerates strings over the input characters by length in lexicographic order and '
                      'returns the first containing every input; no overlaps or dynamic programme.'),
        'mutants': (
            ('keeps-contained-strings', 'Skips the containment pass, so contained strings are merged too.'),
            ('greedy-largest-overlap', 'Repeatedly merges the pair with the largest overlap; on the domain it '
             'also misses the shortest length.'),
            ('first-shortest-kept', 'Keeps the first shortest merge instead of the smallest one.'),
        ),
        'sources': ('J. Gallant, D. Maier, J. A. Storer, On finding minimal length superstrings, Journal of '
                    'Computer and System Sciences 20(1), 1980.',
                    'D. Gusfield, Algorithms on Strings, Trees, and Sequences, Cambridge University Press, '
                    '1997.',
                    'M. Held, R. M. Karp, A dynamic programming approach to sequencing problems, Journal of '
                    'the SIAM 10(1), 1962.'),
    },
    {
        'id': 'dfa-minimization-hopcroft',
        'title': "Finite automaton minimization by Hopcroft's refinement",
        'summary': ('Minimizes a complete deterministic finite automaton by dropping unreachable states and '
                    "refining the accepting split with Hopcroft's work list, then numbers the classes "
                    'breadth-first from the start, which makes the minimal automaton canonical.'),
        'syllabus': ('adm2-18.7',),
        'ontology_classes': ('AlgorithmFamily', 'GraphInput', 'PolynomialTime', 'PureFunction',
                             'Deterministic'),
        'contract': {
            'inputs': ('transitions: a tuple of n rows, each a tuple of k next states; accepting: a tuple of '
                       'n bools; the start state is 0.'),
            'outputs': ("('ok', (table, final)) for the minimal automaton, states numbered breadth-first from "
                        'the start following symbols in increasing order.'),
            'preconditions': ('n >= 1, k >= 1, every row has k entries in 0..n-1, and accepting has n bools.',),
            'postconditions': ('The result accepts exactly the words the input accepts, and no complete '
                               'deterministic automaton with fewer states does.',
                               'States are numbered breadth-first, so inputs accepting the same words give '
                               'equal results.'),
            'failure': "('reject', 'invalid-input') for malformed input.",
            'ties': 'Not applicable: the minimal automaton is unique up to renaming and the numbering is fixed.',
            'arithmetic': 'Integer indexing and set operations only.',
            'effects': PURE,
            'termination': 'Every split adds a block, at most n blocks, and each work-list entry is taken once.',
            'resources': ('O(k * n^2) element operations per work-list entry in this direct form, which keeps '
                          'no inverse transitions. ' + CHECK_LIMIT),
        },
        'domain': {'description': ('Every automaton with 1..3 states over 1 or 2 symbols, with every transition '
                                   'table and accepting set (6132); every automaton with 4 states over 1 symbol '
                                   '(4096); seven malformed inputs.'),
                   'case_count': 10235},
        'implementation': ('sources/dfa_minimization.py', 'minimize'),
        'reference': ('references/dfa_minimization.py', 'reference',
                      'Groups reachable states by their answers on every word of length at most n and builds '
                      'the breadth-first quotient; no partition refinement.'),
        'mutants': (
            ('drops-split-off-work-list', 'When a block not on the work list splits, adds neither half.'),
            ('keeps-unreachable-states', 'Skips the reachability pass and lists unreachable classes too.'),
            ('numbers-by-smallest-state', 'Numbers classes by their smallest state instead of breadth-first.'),
        ),
        'sources': ('J. E. Hopcroft, An n log n algorithm for minimizing states in a finite automaton, in '
                    'Theory of Machines and Computations, Academic Press, 1971.',
                    'T. Knuutila, Re-describing an algorithm by Hopcroft, Theoretical Computer Science 250, '
                    '2001.',
                    'E. F. Moore, Gedanken-experiments on sequential machines, in Automata Studies, Princeton '
                    'University Press, 1956.'),
    },
    {
        'id': 'number-theoretic-transform',
        'title': 'Discrete Fourier transform modulo 17 by radix-2 Cooley-Tukey',
        'summary': ('Computes the discrete Fourier transform over the integers modulo 17, with root of unity '
                    '3^(16/n), for lengths 1, 2, 4, 8 and 16 by bit-reversed reordering and stages of '
                    'butterflies; exact integer arithmetic throughout.'),
        'syllabus': ('adm2-13.11',),
        'ontology_classes': ('AlgorithmFamily', 'SequenceInput', 'NumericInput', 'ExactIntegerArithmetic',
                             'PolynomialTime', 'PureFunction', 'Deterministic'),
        'contract': {
            'inputs': 'values: a tuple of int in 0..16.',
            'outputs': ("('ok', spectrum) with spectrum[j] = sum of values[i] * w^(i*j) mod 17, "
                        'w = 3^(16/n) mod 17, n = len(values).'),
            'preconditions': ('Every value lies in 0..16.', 'n is 1, 2, 4, 8 or 16.'),
            'postconditions': ('spectrum has length n and every entry lies in 0..16.',
                               'spectrum equals the transform defined above, entry by entry.'),
            'failure': ("Checked in this order: ('reject', 'invalid-input') when values is not a tuple of int "
                        "in 0..16; ('reject', 'unsupported-length') for any other length."),
            'ties': 'Not applicable: the transform is a function.',
            'arithmetic': INTEGERS + ' All values are reduced modulo 17.',
            'effects': PURE,
            'termination': 'log2(n) stages of n/2 butterflies each.',
            'resources': 'O(n log n) multiplications modulo 17. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('Every vector of length 1, 2 and 4 over 0..16 (83827); every vector of length '
                                   '8 over {0, 1, 16} (6561); length-16 vectors over {0, 1} with at most two '
                                   'ones (137) and with one value 2..16 at one position (240); nine malformed '
                                   'or unsupported inputs.'),
                   'case_count': 90774},
        'implementation': ('sources/number_theoretic_transform.py', 'number_theoretic_transform'),
        'reference': ('references/number_theoretic_transform.py', 'reference',
                      'Evaluates the defining sum directly with powers by repeated multiplication; no '
                      'reordering or butterflies.'),
        'mutants': (
            ('no-bit-reversal', 'Omits the bit-reversed reordering of the input.'),
            ('inverse-root', 'Uses the inverse root of unity, giving the unscaled inverse transform.'),
            ('twiddle-not-advanced', 'Never advances the butterfly factor within a stage.'),
        ),
        'sources': ('J. W. Cooley, J. W. Tukey, An algorithm for the machine calculation of complex Fourier '
                    'series, Mathematics of Computation 19(90), 1965.',
                    'J. M. Pollard, The fast Fourier transform in a finite field, Mathematics of Computation '
                    '25(114), 1971.'),
    },
    {
        'id': 'civil-date-day-number',
        'title': 'Day number and weekday of a Gregorian date',
        'summary': ('Converts a proleptic Gregorian date to its day count from 1970-01-01 and its ISO '
                    'weekday by the era method: a year starting in March, 400-year eras and a linear month '
                    'formula; invalid months and days are refused.'),
        'syllabus': ('adm2-14.8',),
        'ontology_classes': ('AlgorithmFamily', 'NumericInput', 'ExactIntegerArithmetic', 'PolynomialTime',
                             'PureFunction', 'Deterministic'),
        'contract': {
            'inputs': 'year, month, day: int, astronomical year numbering (year 0 is 1 BC).',
            'outputs': ("('ok', (days, weekday)) with days counted from 1970-01-01 (negative before it) and "
                        'weekday 1 (Monday) to 7 (Sunday).'),
            'preconditions': ('month in 1..12 and day in 1..length of that month in that year, with '
                              'Gregorian leap years (divisible by 4, except centuries not divisible by 400).',),
            'postconditions': ('Consecutive valid dates have consecutive day numbers, and 1970-01-01 is day 0.',
                               'weekday is (days + 3) mod 7 + 1, so 1970-01-01 is a Thursday.'),
            'failure': ("Checked in this order: ('reject', 'invalid-input') when an argument is not an int; "
                        "('reject', 'invalid-date') for a month or day outside the calendar."),
            'ties': 'Not applicable: the conversion is a function.',
            'arithmetic': INTEGERS + ' Floor division and modulo for negative years.',
            'effects': PURE,
            'termination': 'A fixed sequence of integer operations; no loops.',
            'resources': 'O(1) integer operations on numbers of the size of the inputs. ' + CHECK_LIMIT,
        },
        'domain': {'description': ('For 152 years (every year within 2 of a multiple of 100 from -400 to 2400, '
                                   '1968..1972, -4 and 2024), every month 0..13 with every day 0..32 (70224); '
                                   'four malformed inputs.'),
                   'case_count': 70228},
        'implementation': ('sources/civil_date.py', 'days_from_civil'),
        'reference': ('references/civil_date.py', 'reference',
                      'Counts days from year 1 with a leap-year count and a month table; the weekday comes '
                      "from Zeller's congruence; no era or month formula."),
        'mutants': (
            ('no-400-year-exception', 'Treats every century year as common, refusing 29 February 2000.'),
            ('c-style-era-rounding', 'Keeps the C idiom for truncating division under floor division, '
             'which is wrong for negative years.'),
            ('february-in-shifted-year', 'Assigns February to the calendar year instead of the year shifted '
             'to start in March.'),
            ('leap-only-every-400-years', 'Drops the divisible-by-4 rule, so only years divisible by 400 are '
             'leap, refusing 29 February 2024.'),
        ),
        'sources': ('H. Hinnant, chrono-Compatible Low-Level Date Algorithms, 2013.',
                    'E. M. Reingold, N. Dershowitz, Calendrical Calculations, 3rd ed., Cambridge University '
                    'Press, 2008.',
                    'Chr. Zeller, Kalender-Formeln, Acta Mathematica 9, 1887.'),
    },
)
