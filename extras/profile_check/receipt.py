"""State records only. No network commands or device actions."""
from dataclasses import dataclass, field
from uuid import uuid4
from hashlib import sha256
from profiles import Target

@dataclass
class Receipt:
    target: Target
    job: str = field(default_factory=lambda:uuid4().hex,init=False)
    state: str = field(default='prepared',init=False)

    def _record(self,job,digest,expected,new):
        if job!=self.job or digest!=self.target.digest or self.state!=expected:
            raise ValueError('任务、文件或状态不一致。')
        self.state=new

    def sent(self):
        self._record(self.job,self.target.digest,'prepared','sent')

    def readback(self,job,received):
        self._record(job,sha256(received).hexdigest(),'sent','bytes_verified')

    def plan_checked(self,job,digest):
        self._record(job,digest,'bytes_verified','plan_checked')

    def apply_pending(self,job,digest):
        self._record(job,digest,'plan_checked','pending_confirmation')

    def confirmed_by_operator(self,job,digest,observed_left):
        from profiles import decode
        if tuple(observed_left)!=decode(self.target.data)[1]:
            raise ValueError('左侧数值不匹配。')
        self._record(job,digest,'pending_confirmation','operator_confirmed')

    def uncertain(self):
        if self.state!='operator_confirmed':
            self.state='review_required'
