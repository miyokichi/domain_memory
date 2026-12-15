"""Offline-only 3F transport and audit tests. All connections replaced with test doubles."""
from unittest import TestCase
from unittest.mock import patch

from discovery_trial import encode, decode, evaluate
from live3f_run import audit, reservation, SOURCES
from live3f_wire import HOST, PORT, MODEL, packet, infer


class WireTests(TestCase):
    def test_exact_payload(self):
        self.assertEqual(decode(packet("合成例").decode()),dict(model=MODEL,temperature=0,
                         stream=False,messages=[dict(role="user",content="合成例")]))

    @patch("live3f_wire.http.client.HTTPConnection")
    def test_redirect_and_no_retry(self, fake):
        reply = fake.return_value.getresponse.return_value
        reply.status = 307
        result = infer("合成例")
        self.assertIn("error",result)
        self.assertEqual(result["http"],307)
        fake.assert_called_once_with(HOST,PORT,timeout=300)
        fake.return_value.request.assert_called_once_with(
            "POST","/v1/chat/completions",packet("合成例"),{"Content-Type":"application/json"})
        reply.read.assert_not_called()

    @patch("live3f_wire.http.client.HTTPConnection")
    def test_model_or_unexpected_tool(self, fake):
        reply = fake.return_value.getresponse.return_value
        reply.status = 200
        reply.read.return_value = encode(dict(model="incorrect"))
        self.assertEqual(infer("合成例")["error"],"model mismatch")
        msg = dict(content="",tool_calls=[dict(name="dummy")])
        reply.read.return_value = encode(dict(model=MODEL,choices=[dict(message=msg)]))
        self.assertEqual(infer("合成例")["error"],"unexpected tool request")

    @patch("live3f_wire.http.client.HTTPConnection")
    def test_timeout(self, fake):
        fake.return_value.getresponse.side_effect = TimeoutError
        self.assertEqual(infer("合成例")["error"],"TimeoutError")
        self.assertEqual(fake.return_value.request.call_count,1)

    def test_budget_and_spurious_inputs(self):
        for index in (0,34):
            with self.assertRaises(ValueError):
                reservation({},index)
        with self.assertRaises(ValueError):
            reservation(dict(stage="discovery",records=[],extra="unrelated"),1)

    def test_replay_rejects_changed_input_or_output(self):
        from discovery_trial import prompt_for
        from v03f_start import prompts
        task = dict(stage="discovery",records=[dict(obs=str(i),ref=str(i),text="紙") for i in range(6)])
        reservation1 = reservation(task,1)
        event = dict(body='{"definitions":[]}',finish="stop",http=200,model=MODEL,
                     request_sha256=reservation1["sha256"])
        entry = dict(attempt=reservation1,prompt=prompt_for(prompts,task),
                     files=sorted(p.name for p in SOURCES),response=event,result=evaluate(task,event))
        audit(task,entry,reservation1)
        for changes in (dict(files=[]),dict(prompt="changed"),dict(result={}),
                        dict(response=dict(event,request_sha256="changed"))):
            with self.assertRaises(ValueError):
                audit(task,dict(entry,**changes),reservation1)
