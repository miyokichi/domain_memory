"""One child process, one projected observation batch, one fixed LAN destination."""
from hashlib import sha256
import os
from pathlib import Path
import sys


def main():
    root = Path.cwd()
    files = sorted(p.name for p in root.iterdir())
    if files!=["discovery_trial.py","live3f_session.py","live3f_wire.py","prompts.py"]:
        raise ValueError("not in restricted experiment directory")
    sys.path.insert(0,str(root))
    import prompts
    from discovery_trial import decode, encode, evaluate, prompt_for, require
    from live3f_wire import infer, packet
    data = decode(sys.stdin.buffer.read().decode())
    task = data["task"]
    prompt = prompt_for(prompts,task)
    require(sha256(packet(prompt)).hexdigest()==data["sha256"],"unexpected request")
    event = infer(prompt)
    result = evaluate(task,event)
    sys.stdout.buffer.write(encode(dict(pid=os.getpid(),files=files,prompt=prompt,
                                        response=event,result=result)))


if __name__=="__main__":
    main()
