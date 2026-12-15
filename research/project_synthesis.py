"""Only unlabelled inputs and immutable groups are visible here."""
from phase4_io import check,fields,text
from rule_space import states,feature
from question_plan import outcome


def predict(d):
    fields(d,"features vectors cards")
    c=d["features"]
    domain=states(c)
    rows=d["cards"]
    result={}
    for r in rows:
        fields(r,"id methods")
        key=r["id"]
        check(text(key) and key not in result,"duplicate final")
        i=domain.index(feature(c,r["methods"]))
        result[key]=dict(outcome(d["vectors"],i),state=i)
    check(len(result)==8,"final count")
    return result
