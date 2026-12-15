"""Recreate the D32 seed from active initial facts only, without any probe replies."""
from phase4_io import fields,check
from representation_space import synthesize


def predict(job):
    fields(job,"config facts")
    check(job["config"]["domain"]=="D32","domain")
    result=synthesize(job["config"],job["facts"])
    check("rules" in result,result["status"])
    return result
