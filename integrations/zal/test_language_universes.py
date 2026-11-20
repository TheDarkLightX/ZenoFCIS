"""Whole-tree enumeration and whole-card construction for the finite PLG gates."""
from copy import deepcopy
import itertools
import unittest
from unittest.mock import patch

import test_language_publication as pub
import test_language_revise as fixture
from test_language_revise import A, B, INT, TRIPLE, definition, language
from test_language_verdict import evaluate
from test_shift_joint import STAY, GRID, filled, lookup, source_keys


def scalar_trees(model, kinds):
    """Build complete typed trees by integer compositions, without rank decoding."""
    ops = {"add": (["Int","Int"],"Int"), "sub": (["Int","Int"],"Int"),
           "lt": (["Int","Int"],"Bool"), "not": (["Bool"],"Bool")}
    words = {d["id"]: d for d in model["definitions"]}
    rules = [([name], *ops[name]) for name in model["operators"]]
    rules += [(["call", name], w["args"], w["result"]) for name,w in words.items()]
    shells = {}
    start = model["grammar"]["start"]
    def subst(body, values):
        if body[0] == "arg":
            return values[body[1]]
        if body[0] == "Int":
            return body
        return [body[0], *(subst(c,values) for c in body[1:])]
    for size in range(1, model["grammar"]["surface_nodes"] + 1):
        for sort in ("Int","Bool"):
            trees = []
            if size == 1:
                leaves = [["port",i] for i,k in enumerate(kinds) if k == sort]
                leaves += [lit for lit in model["literals"] if lit[0] == sort]
                trees.extend((leaf,leaf) for leaf in leaves)
            for head, inputs, result in rules:
                if result != sort:
                    continue
                for split in itertools.product(range(1,size),repeat=len(inputs)):
                    if sum(split) != size-1:
                        continue
                    for children in itertools.product(*(shells[k,n] for k,n in zip(inputs,split))):
                        cores = [c for _,c in children]
                        core = subst(words[head[1]]["body"],cores) if head[0]=="call" else [*head,*cores]
                        trees.append(([*head, *(s for s,_ in children)], core))
            shells[sort,size] = trees
        yield from shells[start,size]


class Universes(unittest.TestCase):
    setUp = fixture.Production.setUp
    write = fixture.Production.write
    issue = fixture.Production.issue
    learn_task = fixture.Production.learn_task
    verdict = pub.Decisions.verdict
    joint_case = fixture.Production.joint_case

    @unittest.skipUnless(fixture.NATIVE,"requires PLG_NATIVE")
    def test_all_scalar_ranks_and_first_unissued(self):
        bit = {"kind":"Bool"}
        rev = definition("rev", ["sub",B,A], ["Int","Int"])
        inc = definition("inc", ["add",A,["Int","1"]])
        identity = definition("identity", A, ["Bool"], "Bool")
        cases = [
            (language(size=7), (INT,INT), {**INT,"max":4},
             [["Input",0],["Input",1],["Add",0,0],["Add",2,0],["Add",3,1]],lambda x,y:3*x+y,102),
            (language([rev],size=5,operators=["sub"]), (INT,INT), {**INT,"min":-1},
             [["Input",0],["Input",1],["Sub",0,1]],lambda x,y:x-y,74),
            (language([identity],size=4,operators=["not"],start="Bool"), (bit,),bit,
             [["Input",0]],lambda x:x,15),
            (language([inc],size=5,literals=[["Int","1"]]), (INT,),INT,
             [["Input",0]],lambda x:x,None),
            (language(size=3,operators=["lt","not"],start="Bool"), (bit,INT),bit,
             [["Input",0]],lambda b,x:b,None)]
        for model, domains, output, program, target, count in cases:
            with self.subTest(model=model):
                task = self.learn_task(program,domains,output)
                base = {**model,"definitions":[]}
                issue = self.issue([task],base)
                rows = list(itertools.product(*[(False,True) if d["kind"]=="Bool" else
                                                range(d["min"],d["max"]+1) for d in domains]))
                trees = list(scalar_trees(model,[d["kind"] for d in domains]))
                if count:
                    self.assertEqual(len(trees),count)
                for rank,(surface,core) in enumerate(trees,1):
                    code,doc = self.verdict("scalar",issue,model,{"task":"task","rank":rank})
                    e = doc["evidence"]
                    failed = next((i for i,row in enumerate(rows) if evaluate(core,row)!=target(*row)),None)
                    self.assertEqual((e.get("surface"),e.get("expanded")), (surface,core), (rank,doc))
                    self.assertEqual((code,doc["status"]), (0,"qualified") if failed is None
                                     else (2,"candidate-term-refuted"),rank)
                    self.assertEqual(e.get("lowest_failing_row",{}).get("ordinal"),failed)
                code,doc = self.verdict("scalar",issue,model,{"task":"task","rank":len(trees)+1})
                self.assertEqual((code,doc["evidence"]["class"]),(2,"open"))

    def compare_cards(self, task, profile, base, model, expressions):
        """Independently construct every whole card and compare the exact judge argument.

        One real family invocation per design suffices after file/operand equality.
        The oracle takes per-rank expressions from the fixture, never from PLG.
        """
        import language_joint
        from language_verdict import issue as issuer, joint
        issue = self.issue([task],base,profile,adapter="joint")
        ctx = issuer.load_issue(issue)
        task, = ctx["tasks"]
        request_path = self.root / task["adapter"]["request_template"]["path"]
        req = pub.read(request_path)
        base_card = pub.read(self.root / req["base"]["path"])
        axes = req["encoder_axes"]
        keys = [source_keys(request_path,a["from"]) for a in axes]
        producer = self.root / "producer"
        language_joint.joint(task,model,producer,ctx["limits"])
        menus = pub.read(producer/"language-request.json")["decoder"]["menus"]
        self.assertEqual(menus,{h:[{"text":pub.choice(i,e),"expression":e} for i,e in enumerate(es,1)]
                                for h,es in expressions.items()})
        holes = sorted(expressions)
        actual_judge = joint.shift_family.check_path
        wins = []
        for selected in itertools.product(*(enumerate(expressions[h],1) for h in holes)):
            choices = {h:pub.choice(i,e) for h,(i,e) in zip(holes,selected)}
            decoder = filled(req["decoder"]["skeleton"],dict(zip(holes,[e for _,e in selected])))
            for leaves in itertools.product(*(itertools.product(a["image"],repeat=len(k))
                                                 for a,k in zip(axes,keys))):
                expected = deepcopy(base_card)
                expected["decoder"] = {"interface":req["decoder"]["interface"],"program":{
                    "schema":"zal/finite-expression/1","expression":decoder}}
                tables = {}
                for a,k,values in zip(axes,keys,leaves):
                    tables[a["from"]] = dict(zip(map(str,k),values))
                    expected["encoder"]["expression"][1]["variables"][1][a["to"]] = lookup(a["from"],k,values)
                judged = []
                def compare(path, **kw):
                    card = pub.read(path)
                    expected["id"] = card["id"]
                    for role in ("source","target"):
                        source = self.root / base_card[role]["path"]
                        self.assertEqual((path.parent / card[role]["path"]).read_bytes(),source.read_bytes())
                        expected[role]["path"] = card[role]["path"]
                    self.assertEqual(card,expected)
                    self.assertEqual(pub.read(kw["development"]),pub.read(self.root / req["values"]["development"]))
                    self.assertEqual(pub.read(kw["held_out"]),pub.read(self.root / req["values"]["replay_held_out"]))
                    report = actual_judge(path,**kw)
                    judged.extend(report["development"]+report["held_out"])
                    return report
                candidate = {"task":task["id"], "designs":[{"choices":choices,"tables":tables}]}
                with patch.object(joint.shift_family,"check_path",compare):
                    status,evidence = joint.card_check(ctx,task,model,candidate)
                agrees = bool(judged) and all(i["verdict"]=="Found" and i["coverage"]["completed"]
                                               for i in judged)
                self.assertEqual((status,evidence["designs"][0]["agrees"]),
                                 ("card-qualified" if agrees else "no-verdict",agrees))
                if agrees:
                    wins.append(tuple(i for i,_ in selected))
        return wins

    def test_binary_card_universe(self):
        one = ["Int","1"]
        def flip(q):
            fields=q["decoder"]["skeleton"][1]["variables"][1]
            fields["p"]=["sub",["const",1],fields["p"]]
            for key,n in [("card_allowance",12),("fold_allowance",6),("replay_allowance",24)]:
                q[key]={"value":n,"reason":"Six decoder ranks, two images, four encoder tables."}
            for key in ("budget_work","replay_budget_work"):
                q[key]["value"] += q["machine_row_allowance"]["value"]*21
            card = pub.read(self.root / "base.json")
            card["semantic_bound"]["steps"] += 21
            q["base"] = fixture.pin(self.write("base.json",card))
        task,profile=self.joint_case(STAY,"positive.json",["p","c"],flip)
        task["domain"][1]=task["ports"][1]["domain"]={**INT,"max":3}
        profile.update(operators=["add","sub"],literals=[one])
        base=language(size=3,operators=[])
        word=definition("flip_second",["sub",["add",one,["sub",A,A]],B],["Int","Int"])
        p,c=pub.project("p"),pub.project("c")
        expressions=[p,c,*[["sub",["add",["const",1],["sub",a,a]],b] for a,b in itertools.product([p,c],repeat=2)]]
        wins=self.compare_cards(task,profile,base,{**base,"definitions":[word]},{"d":expressions})
        self.assertCountEqual(wins,[(3,),(5,)]*4)

    def test_stay_and_literal_card_universes(self):
        for literal in (False,True):
            def modify(req):
                if literal:
                    fields=req["decoder"]["skeleton"][1]["variables"][1]
                    fields["p"]=["if",["eq",["const",["shared","d"]],["list",["const","shared"],["const","d"]]],
                                 ["const",0],["shared","d"]]
            task,profile=self.joint_case(STAY,"positive.json",["p"],modify)
            base=language(size=2)
            wins=self.compare_cards(task,profile,base,base,{"d":[pub.project("p")]})
            self.assertEqual(wins,[] if literal else [(1,)]*4)

    def test_grid_predecessor_universe(self):
        def modify(req):
            decoder=req["decoder"]
            drop=decoder["skeleton"][1]["variables"][2][1]
            drop["a"]=decoder["menus"]["DA"][0]["expression"]
            drop["a"][2]=["shared","DA"]
            drop["b"]=decoder["menus"].pop("DB")[1]["expression"]
        task,profile=self.joint_case(GRID,"request.json",["a"],modify)
        one=["Int","1"]
        profile.update(operators=["sub"],literals=[one])
        base=language(size=2,operators=[])
        wins=self.compare_cards(task,profile,base,{**base,"definitions":[definition("pred",["sub",A,one])]},
                                {"DA":[pub.project("a"),["sub",pub.project("a"),["const",1]]]})
        self.assertTrue(wins)
        self.assertEqual(set(wins),{(2,)})
