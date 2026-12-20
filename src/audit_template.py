import jinja2,collect_local as c
from jinja2.sandbox import ImmutableSandboxedEnvironment
env=ImmutableSandboxedEnvironment()
answers={j['job_id']:c.render(j['group'].split('-')[1],j['prompt'])==env.from_string(c.load(c.HERE/'templates.json')[j['group'].split('-')[1]]['chat_template']).render(messages=[{'role':'user','content':j['prompt']}],add_generation_prompt=True,tools=None) for j in c.jobs()}
assert all(answers.values())
print('matching chat format for',len(answers),'tasks')
c.save(c.HERE/'checks/template_check.json',dict(utc=c.now(),jinja=jinja2.__version__,template=c.filehash(c.HERE/'templates.json'),verified=answers),True)