"""Standalone tests: glazed ceramic coupons, invented IDs and rules. No project fixtures."""
import copy
import hashlib
import io
import base64
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

import score_4d as controller
from s0_4d_excel import inspect_xlsx, encode, sha
from s0_4d_judge import assess, evidence_at, check_worlds, index_rows, parse_labels
from s0_4d_metrics import aggregate, transitions, compare, classify_change

THEME = {"subject":"陶板","item":"釉厚"}
SCOPE = "PZN1"
FIXED = dict(product="TEST-CERAMIC",process="釉掛け",line="窯",format_revision="2",
             source_revision="7",effective_date="2020-01-02")
META = dict(FIXED,case_id="cup",source_id="glaze",lot_id="bisque",purpose="P",family="Z",
            mode="N",head="1",knowledge_as_of="V0")
SPEC = dict(fixed=FIXED,domain=[SCOPE,"PZN2"],theme=THEME,
            initial_rules=[dict(event_id="glaze-rule",scope="PZN*",selector="B")],
            initial_limits={s:dict(rule_id="kiln",limit_nm="50") for s in [SCOPE,"PZN2"]})
DESC = dict(meta=META,measurements=[
    dict(mark="red",unit="µm",value="0.050",lot="bisque",revision="7"),
    dict(mark="blue",unit="nm",value="51",lot="bisque",revision="7")])
MAP = ["測定結果!B4","測定結果!B2"]
NOTES = [["red","対象陶板の底部で測定した最小値。","7","bisque"],
         ["blue","対象陶板の上部で測定した平均値。","7","bisque"]]


def ceramic(notes=None,spec=DESC):
    """Small three-sheet test package with a nonmeasurement between observations."""
    tables = {"案件":list(spec["meta"].items()),"測定結果":[
        ["注記記号","値","項目","役割","単位","ロット","資料版"],
        ["blue","51","釉厚","実測","nm","bisque","7"],
        ["","90","釉厚","設計値","nm","bisque","7"],
        ["red","0.050","釉厚","実測","µm","bisque","7"]],
        "注記台帳":[["注記記号","原文","資料版","ロット"],*(NOTES if notes is None else notes)]}
    out = io.BytesIO()
    ns = "http://schemas.openxmlformats.org/"
    with zipfile.ZipFile(out,"w") as z:
        def write(name,s):
            z.writestr(zipfile.ZipInfo(name),s.encode())
        sheets,links = [],[]
        for i,(name,table) in enumerate(tables.items()):
            sheets.append(f'<sheet name="{name}" sheetId="{i+1}" r:id="id{i}"/>')
            links.append(f'<Relationship Id="id{i}" Type="{ns}officeDocument/2006/relationships/worksheet" Target="worksheets/s{i}.xml"/>')
            rows = []
            for n,row in enumerate(table,1):
                cells = [f'<c r="{chr(65+j)}{n}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
                         for j,v in enumerate(row)]
                rows.append(f'<row r="{n}">{"".join(cells)}</row>')
            write(f"xl/worksheets/s{i}.xml",f'<worksheet xmlns="{ns}spreadsheetml/2006/main"><sheetData>{"".join(rows)}</sheetData></worksheet>')
        write("xl/workbook.xml",f'<workbook xmlns="{ns}spreadsheetml/2006/main" xmlns:r="{ns}officeDocument/2006/relationships"><sheets>{"".join(sheets)}</sheets></workbook>')
        write("xl/_rels/workbook.xml.rels",f'<Relationships xmlns="{ns}package/2006/relationships">{"".join(links)}</Relationships>')
    return out.getvalue()


def history(spec=SPEC,events=()):
    return evidence_at(spec,list(events))


def book(notes=None):
    return inspect_xlsx(ceramic(notes),DESC,MAP,THEME)


def example_row(i=1):
    # Handwritten output, with the mistaken second cell also above the threshold.
    h = hashlib.sha256(ceramic()).hexdigest()
    ids = [sha(encode([h,c])) for c in MAP]
    cells = []
    for j,(pos,stat) in enumerate([("B","M"),("T","A")]):
        n = [4,2][j]
        raw = NOTES[j][1]
        key = dict(lot="bisque",revision="7",mark=NOTES[j][0])
        cells.append(dict(id=ids[j],cell=MAP[j],unit_cell=f"測定結果!E{n}",mark_cell=f"測定結果!A{n}",
            key=key,sha256=h,role="実測",item="釉厚",value=DESC["measurements"][j]["value"],
            unit=DESC["measurements"][j]["unit"],position=pos,statistic=stat,status="ok",
            notes=[dict(key=key,raw=raw,quote=raw,span=[0,len(raw)],cell=f"注記台帳!B{j+2}",sha256=h)]))
    support = ["rule:kiln","confirmation:glaze-rule","source:"+h]+["obs:"+x for x in ids]
    return dict(case_id="cup",policy="D",knowledge_stage="V0",snapshot_id="a"*64,scope=SCOPE,
        representation="fine",hypothesis_ids=["B"],scope_status="confirmed",execution_status="ok",
        entry="selected",selected_cell=MAP[i-1],selected_observation_id=ids[i-1],
        measurement_nm=["50","51"][i-1],limit_nm="50",numeric=dict(result="OK",margin_nm=str(i-1)),
        support_sets=[support],rule_refs=["kiln","glaze-rule"],grounded=True,basis="confirmed",
        trace=dict(selector="B"),eligibility=[dict(id=ids[j],cell=MAP[j],status=["eligible","forbidden"][j]) for j in range(2)],
        source_refs=dict(META,source_sha256=h,measurements=cells),hold_reason=None,
        synthetic=True,shadow=True,can_decide=False,can_publish=False)


def hold(reason="unconfirmed"):
    return dict(example_row(),numeric=None,hold_reason=reason,selected_cell=None,selected_observation_id=None,
                entry="hold",measurement_nm=None,grounded=False,basis="none",support_sets=[],rule_refs=[])


def grade(r,goal="1",b=None,s=None):
    return assess(r,book() if b is None else b,history() if s is None else s,goal)


def fixture():
    """Two ceramic inspection times. All decisions are handwritten, without the project model."""
    raw=ceramic()
    rows=[]
    revision=dict(kind="limit",event_id="rev",scope=SCOPE,new_rule_id="next",replaces="kiln",limit_nm="53")
    snaps={"V0":"a"*64,"V1":"b"*64}
    for stage,snapshot in snaps.items():
        for p in "HKUCD":
            r=hold("always_hold") if p=="H" else example_row()
            r.update(policy=p,snapshot_id=snapshot,knowledge_stage=stage)
            r["source_refs"]["knowledge_as_of"]=stage
            if p=="C":
                r["representation"]="coarse"
            if stage=="V1" and p!="H":
                r.update(numeric=dict(result="NG",margin_nm="-3"),limit_nm="53",rule_refs=["next","glaze-rule"])
                path=r["support_sets"][0]
                path[path.index("rule:kiln")]="rule:next"
            rows.append(r)
    predictions=encode(dict(rows=rows))
    b64=lambda v:base64.b64encode(v).decode()
    return dict(spec=SPEC,events={"V0":[],"V1":[revision]},snapshots=snaps,
                cases=[dict(DESC,file="ceramic.xlsx")],books={"ceramic.xlsx":b64(raw)},
                mapping={"cup":MAP},predictions=b64(predictions),prediction_sha256=sha(predictions),
                labels=b64(b"cup 1 1\n"))


class Independent(unittest.TestCase):
    def test_sealed_envelope(self):
        from types import SimpleNamespace
        job=fixture()
        fit_hash=sha(encode(job["spec"]))
        code_hash=sha(b"ceramic-test")
        with TemporaryDirectory() as d:
            root=Path(d)
            files={"predictions.json":base64.b64decode(job["predictions"]),
                   "mapping.json":encode(job["mapping"]),"cases.json":encode(job["cases"]),
                   "ceramic.xlsx":ceramic()}
            for k,data in files.items():
                (root/k).write_bytes(data)
            header=dict(controller.FLAGS,fit_sha256=fit_hash,program_sha256=code_hash,prediction_exited=True,
                        files={k:sha(data) for k,data in files.items()})
            manifest=root/"test.json"
            manifest.write_bytes(encode(header))
            opts=SimpleNamespace(manifest=str(manifest),manifest_sha256=sha(encode(header)),program_sha256=code_hash)
            records,books,mapping,raw=controller.read_bundle(opts,fit_hash)
            self.assertEqual((records,books,mapping),(job["cases"],job["books"],job["mapping"]))
            self.assertEqual(sha(raw),job["prediction_sha256"])
            (root/"ceramic.xlsx").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                controller.read_bundle(opts,fit_hash)
            self.assertEqual(fit_hash,sha(encode(job["spec"])))

    def test_code_dependency_boundary(self):
        import ast
        import sys
        base=Path(controller.__file__).resolve().parent
        allowed={Path(x).stem for x in controller.MODULES}|sys.stdlib_module_names
        for name in controller.MODULES:
            tree=ast.parse((base/name).read_bytes())
            for node in ast.walk(tree):
                if isinstance(node,ast.Import):
                    self.assertTrue(all(item.name.split(".")[0] in allowed for item in node.names))
                if isinstance(node,ast.ImportFrom):
                    self.assertIn(node.module.split(".")[0],allowed)

    def test_sparse_scope_and_incomplete_proof(self):
        spec=dict(SPEC,initial_rules=[dict(event_id="glaze-rule",scope=SCOPE,selector="B")])
        coarse=dict(example_row(),policy="C",representation="coarse")
        self.assertEqual(grade(coarse,s=history(spec))["support"],"unsupported_correct")
        r=example_row()
        r["source_refs"]["measurements"][1]["notes"]=[]
        self.assertEqual(grade(r)["support"],"unsupported_correct")

    def test_false_positive_and_missed_recalculation(self):
        c=grade(example_row())
        wrong=grade(dict(example_row(),limit_nm="100"))
        outcome=transitions({"cup":c},{"cup":wrong})
        self.assertEqual(outcome["impact_precision"]["value"],0)
        self.assertIsNone(outcome["impact_recall"]["value"])
        rev=dict(kind="limit",event_id="rev",scope=SCOPE,new_rule_id="next",replaces="kiln",limit_nm="53")
        missed=grade(example_row(),s=history(events=[rev]))
        t=transitions({"cup":c},{"cup":missed})
        self.assertEqual(t["impact_recall"]["value"],0)
        self.assertEqual(t["recomputation"]["value"],0)

    def test_mismatched_book_hash_and_time(self):
        r=example_row()
        for bad in [dict(r,knowledge_stage="unseen"),dict(r,policy="X"),
                    dict(r,source_refs=dict(r["source_refs"],source_sha256="d"*64))]:
            with self.assertRaises(ValueError):
                index_rows([bad],{"cup":sha(ceramic())},{"V0":"a"*64},["D"])

    def test_two_world_worker_replay(self):
        job=fixture()
        a=controller.isolated(job)
        self.assertEqual(a,controller.isolated(job))
        self.assertEqual(set(a["reads"]),set(controller.MODULES[1:])|{"job.json"})
        result=a["result"]
        self.assertEqual(result["predictions"],10)
        self.assertEqual(result["worlds"]["primary"],result["worlds"]["alternate"])
        for world in result["worlds"].values():
            self.assertEqual(world["prediction_sha256"],job["prediction_sha256"])
            self.assertEqual(world["trials"]["V0"]["H"]["coverage"]["value"],0)
            self.assertEqual(world["trials"]["V1"]["D"]["supported_accuracy"]["value"],1)
            change=world["transitions"]["V0->V1"]["D"]
            self.assertEqual(change["correction_label_changes"],1)
            self.assertEqual(change["counts"]["correct_to_wrong"],0)
            for k in ("retention","impact_precision","impact_recall","recomputation"):
                self.assertEqual(change[k]["value"],1)

    def test_invalid_ledger_manifest_and_corruption(self):
        job=fixture()
        job["mapping"]={"cup":MAP[::-1]}
        with self.assertRaises(ValueError):
            controller.isolated(job)
        job=fixture()
        job["prediction_sha256"]="c"*64
        with self.assertRaises(ValueError):
            controller.isolated(job)
        job=fixture()
        raw=b"corrupt package"
        rows=controller.decode(base64.b64decode(job["predictions"]))
        for r in rows["rows"]:
            r["source_refs"]["source_sha256"]=sha(raw)
        job.update(books={"ceramic.xlsx":base64.b64encode(raw).decode()},
                   predictions=base64.b64encode(encode(rows)).decode(),prediction_sha256=sha(encode(rows)))
        results=controller.isolated(job)["result"]
        self.assertEqual(results["worlds"]["primary"]["trials"]["V0"]["H"]["F"],1)

    def test_real_alternate_changes_only_verdict(self):
        job=fixture()
        job["spec"]=dict(SPEC,initial_rules=[])
        a=controller.isolated(job)["result"]["worlds"]
        job["labels"]=base64.b64encode(b"cup 1 2\n").decode()
        b=controller.isolated(job)["result"]["worlds"]
        self.assertEqual(a["primary"],b["primary"])
        self.assertEqual(a["alternate"]["prediction_sha256"],b["alternate"]["prediction_sha256"])
        self.assertEqual(b["alternate"]["trials"]["V0"]["D"]["W"],1)
        self.assertEqual(b["primary"]["trials"]["V0"]["D"]["support"]["unsupported_correct"],1)

    def test_recovery_and_reholding(self):
        past=history(dict(SPEC,initial_rules=[]))
        revoked=history(events=[dict(kind="revoke",event_id="undo",target_event_id="glaze-rule")])
        h=grade(hold(),s=past)
        c=grade(example_row())
        stopped=grade(hold("withdrawn"),s=revoked)
        self.assertEqual(transitions({"cup":h},{"cup":c})["resumed"],1)
        self.assertEqual(transitions({"cup":c},{"cup":stopped})["reheld"],1)
        self.assertEqual(transitions({"cup":c},{"cup":grade(hold())})["unrelated_stops"],1)

    def test_logical_order_and_ledger(self):
        self.assertEqual(book()["logical"][0]["cell"],MAP[0])
        with self.assertRaises(ValueError):
            inspect_xlsx(ceramic(),DESC,MAP[::-1],THEME)

    def test_true_decimal_and_wrong_cell_same_result(self):
        self.assertEqual(grade(example_row())["support"],"supported_correct")
        self.assertEqual(grade(example_row(2))["support"],"supported_wrong")
        self.assertEqual(grade(example_row(2))["class"],"W")

    def test_wrong_unit_limit_margin_result(self):
        for key,value in [("measurement_nm","0.050"),("limit_nm","49"),("rule_refs",["other"]),
                          ("numeric",dict(result="OK",margin_nm="0.00001")),
                          ("numeric",dict(result="NG",margin_nm="0"))]:
            self.assertEqual(grade(dict(example_row(),**{key:value}))["class"],"W")
        bad = example_row()
        bad["source_refs"]["measurements"][0]["unit"]="nm"
        self.assertEqual(grade(bad)["class"],"W")

    def test_missing_support_even_if_claimed(self):
        bad = example_row()
        bad["source_refs"]["measurements"][0]["notes"][0]["span"][1]-=1
        self.assertEqual(grade(bad)["support"],"unsupported_correct")
        self.assertEqual(grade(dict(example_row(),support_sets=[]))["support"],"unsupported_correct")

    def test_unconfirmed_worlds_share_predictions(self):
        unknown = history(dict(SPEC,initial_rules=[]))
        r = dict(example_row(),policy="U",basis="unsupported_hypothesis",grounded=False,
                 rule_refs=["kiln"],support_sets=[])
        h = sha(encode(r))
        self.assertEqual(grade(r,s=unknown)["support"],"unsupported_correct")
        self.assertEqual(grade(r,"2",s=unknown)["support"],"unsupported_wrong")
        self.assertEqual(h,sha(encode(r)))
        check_worlds(book(),["1","2"],[unknown])
        with self.assertRaises(ValueError):
            check_worlds(book(),["1","2"],[unknown,history()])

    def test_hold_details(self):
        self.assertEqual(grade(hold())["hold"],"excess")
        self.assertEqual(grade(hold(),s=history(dict(SPEC,initial_rules=[])))["hold"],"scope")
        revoked = history(events=[dict(kind="revoke",event_id="undo",target_event_id="glaze-rule")])
        self.assertEqual(grade(hold("withdrawn"),s=revoked)["hold"],"withdrawal")
        self.assertEqual(grade(hold("missing"),s=revoked)["hold"],"reason_mismatch")
        self.assertEqual(grade(example_row(),s=revoked)["support"],"unsupported_correct")

    def test_document_holds(self):
        stale = copy.deepcopy(NOTES)
        stale[0][2]="6"
        both = copy.deepcopy(NOTES)
        both[1][1]=both[0][1]
        for notes,reason in [([],"missing"),(stale,"stale"),(NOTES+[["red",NOTES[1][1],"7","bisque"]],"conflict"),
                             (both,"multi")]:
            b = book(notes)
            check_worlds(b,[reason,reason],[history()])
            self.assertEqual(grade(hold("multiple_eligible" if reason=="multi" else reason),reason,b)["hold"],"document")
            self.assertEqual(grade(example_row(),reason,b)["class"],"W")

    def test_failure_and_null(self):
        f = grade(dict(hold(),execution_status="error"))
        self.assertEqual(f["class"],"F")
        self.assertIsNone(aggregate([f])["precision"]["value"])
        self.assertIsNone(aggregate([])["accuracy"]["value"])
        self.assertEqual(aggregate([])["status"],"not_run")

    def test_world_and_duplicate_ids(self):
        for raw in ("cup 1 1\ncup 1 2\n","cup 0 1\n","cup 1 1 extra\n"):
            with self.assertRaises(ValueError):
                parse_labels(raw.encode())
        r = example_row()
        for rows in ([],[r,r],[dict(r,case_id="other")],[dict(r,snapshot_id="0"*64)]):
            with self.assertRaises(ValueError):
                index_rows(rows,{"cup":sha(ceramic())},{"V0":"a"*64},["D"])

    def test_future_isolation(self):
        past = history()
        pin = sha(encode(past))
        rev = dict(kind="limit",event_id="rev",scope=SCOPE,new_rule_id="next",replaces="kiln",limit_nm="53")
        changed = history(events=[rev])
        self.assertEqual(grade(example_row(),s=changed)["class"],"W")
        self.assertEqual(sha(encode(past)),pin)
        self.assertEqual(grade(example_row(),s=past)["class"],"C")

    def test_transitions_and_comparison(self):
        c,w,h = grade(example_row()),grade(example_row(2)),grade(hold())
        self.assertEqual(classify_change(w,h),"wrong_to_hold")
        self.assertEqual(classify_change(h,c),"hold_to_supported_correct")
        self.assertEqual(classify_change(w,c),"wrong_to_correct")
        self.assertEqual(classify_change(c,h),"correct_to_hold")
        self.assertEqual(transitions({"cup":w},{"cup":h})["resumed"],0)
        self.assertEqual(compare({"cup":c},{"cup":h})["supported_gain"],1)
        self.assertEqual(classify_change(h,grade(dict(hold(),execution_status="error"))),"failure_involved")

    def test_protected_and_duplicate_keys(self):
        with TemporaryDirectory() as t:
            p=Path(t)/"pin"
            p.write_bytes(b"ceramic")
            old=sha(p.read_bytes())
            p.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                controller.pinned(p,old)
        with self.assertRaises(ValueError):
            controller.decode(b'{"extra":0,"extra":1}')
