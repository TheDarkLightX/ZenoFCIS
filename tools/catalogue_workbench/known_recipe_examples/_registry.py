"""Fixed tiny fixtures with independently hand-calculated expected semantics.

No expected value is obtained by executing its candidate. These examples show
useful edge semantics, but are not exhaustive tests or composition admission.
All fixture data is transitively immutable. Entries are deliberately not an
extensible caller API: exact catalogue IDs select fixed source/function/data.
"""
# id, module, function, arguments, expected semantic output, projection, rationale
RECIPES = (
 ('algo.lower-bound.v1','sequences','lower_bound',((-2,0,0,3),0),('ok',1),'identity','First zero is index 1; duplicate zeros must not be skipped.'),
 ('algo.stable-merge-sort.v1','sequences','stable_merge_sort',(((2,10),(1,20),(2,30),(1,40)),),('ok',((1,20),(1,40),(2,10),(2,30))),'identity','Sort keys while retaining original payload order for both equal-key pairs.'),
 ('algo.prefix-range-sum.v1','sequences','prefix_range_sum',((3,-2,7,1),1,3),('ok',5),'identity','Half-open slice [1,3) contains -2 and 7, totaling 5.'),
 ('algo.maximum-subarray.v1','sequences','maximum_subarray',((-4,3,-1,2,-5),),('ok',4),'identity','The contiguous block 3,-1,2 totals 4; summing all positives would give 5.'),
 ('algo.bfs.v1','graphs','bfs',(5,((0,1),(0,2),(1,3),(2,3)),0),('ok',(0,1,1,2,None)),'identity','Two equally short routes reach 3 in two hops; vertex 4 is unreachable.'),
 ('algo.topological-sort.v1','graphs','topo',(4,((0,2),(1,2),(2,3))),('ok',(0,1,2,3)),'identity','Lexicographically first topological order respects both prerequisites of 2.'),
 ('algo.dijkstra.v1','graphs','dijkstra',(5,((0,1,5),(0,2,1),(1,3,1),(2,1,1),(2,3,7)),0),('ok',(0,2,1,3,None)),'identity','The cheaper indirect route improves 1 from 5 to 2, then reaches 3 at 3.'),
 ('algo.kruskal-forest.v1','graphs','kruskal',(5,((0,1,3),(0,2,1),(1,2,2),(3,4,-1))),('ok',((3,4,-1),(0,2,1),(1,2,2))),'identity','Two disconnected components require a forest; skip the weight-3 cycle edge.'),
 ('algo.lcs-length.v1','dynamic','lcs',((1,2,1),(2,1,2)),('ok',2),'identity','A common subsequence of length 2 exists, but distinct full sequences exclude length 3.'),
 ('algo.edit-distance.v1','dynamic','edit_distance',((1,2,3),(1,4,3,5)),('ok',2),'identity','Replace 2 by 4 and insert 5; the length difference alone is insufficient.'),
 ('algo.zero-one-knapsack.v1','dynamic','knapsack',(((2,3),(3,4),(4,5)),5),('ok',7),'identity','Choose weights 2 and 3 for value 7, with each item used at most once.'),
 ('algo.interval-scheduling.v1','greedy','interval_schedule',(((0,3),(2,4),(3,6),(6,7)),),('ok',(0,2,3)),'identity','Half-open touching intervals 0,2,3 are mutually compatible.'),
 ('algo.integer-power.v1','power','power',(-3,5),('ok',-243),'identity','Five factors of -3 give -243; odd exponent retains the negative sign.'),
 ('algo.euclidean-gcd.v1','integers','gcd',(-84,30),('ok',6),'identity','Common positive divisors have maximum 6; signs are normalized.'),
 ('algo.integer-square-root.v1','integers','integer_sqrt',(80,),('ok',8),'identity','8 squared is 64 <=80, while 9 squared is 81 >80.'),
 ('upper_bound_sorted_integer_tuple','bounds','upper_bound',((-2,0,0,3),0),('ok',3),'identity','The first element strictly greater than zero is index 3.'),
 ('equal_range_count_membership_composition','bounds','equal_range',((-2,0,0,3),0),('ok',1,3,2,True),'identity','Equal zeros occupy [1,3), giving count 2 and membership true.'),
 ('algo.sliding-window-extrema-earliest.v1','windows','window_extrema',((3,1,1,4),3),('ok',((1,1,3,0),(1,1,4,3))),'identity','Both windows choose earliest minimum index 1 rather than duplicate index 2.'),
 ('monotone-batch-lower-bound','batch','batch',((-3,0,0,5),(-4,0,0,4,6)),('ok',(0,1,1,3,4)),'batch','Nondecreasing duplicate queries reuse a finger without skipping equal values.'),
 ('thresholded-unit-levenshtein','threshold','distance',((1,2,3),(1,4,3),1),('distance',1),'identity','One substitution meets threshold 1 exactly.'),
 ('zero-one-bfs','zero_one','shortest_distances',(5,((0,1,1),(0,2,0),(2,1,0),(1,3,1)),0),('ok',(0,0,0,1,None),'') ,'distances','A later zero-cost path improves 1; vertex 4 stays unreachable.'),
 ('strong-components-condensation','scc','scc',(5,((0,1),(1,0),(1,2),(2,3),(3,2),(3,4))),('ok',((0,1),(2,3),(4,)),(0,0,1,1,2),((0,1),(1,2))),'scc','Two 2-cycles collapse into components; the quotient is a 3-node chain.'),
 ('bellman-ford-negative-weights','bellman','shortest_distances',(5,((0,1,4),(0,2,5),(1,2,-2),(2,3,3)),0),('ok',(0,4,2,5,None),''),'distances','The negative edge improves distance to 2; no cycle exists and 4 is unreachable.'),
 ('persistent-range-sum-point-assignment','persistent','build',((2,-1,4,3),),('ok',8,14,3,9,8),'persistent','Assign index 1 to 5: total changes 8→14 and [1,3) 3→9, while the old version remains 8.'),
)
