"""One-time SFTP delivery and verified data check. Never sends a task or command."""
import asyncio
from getpass import getpass
from pathlib import Path
import json
from uuid import uuid4
from sid4_link import WORK, connect
from sid4_loop import BASE, REFERENCE, sha, require, recommend, training, validate


async def stage(files, report):
    directory=await files.sftp.realpath("SID4_Exchange")
    report["directory"]=directory
    print("SFTP",directory)
    test="probe-"+uuid4().hex+".check"
    await files.publish(test, b"Connectivity and readback test only. Not a profile.")
    report["probe"]="verified"
    print("Read/write/rename and readback OK")
    payload=(WORK/"receiver/SID4_Receiver.exe").read_bytes()
    require(sha(BASE)==REFERENCE,"Reference mismatch")
    for name,raw in (("00102.txt",BASE), ("SID4_Receiver.exe",payload)):
        old=await files.read(name,1048576)
        if old is None:
            await files.publish(name,raw)
        else:
            require(old==raw, name+" already exists with different bytes; not replacing")
        report[name]=sha(raw)
        print(name,len(raw),sha(raw))
    raw=recommend(training((WORK/"BO/lhs_data.csv").read_bytes()))
    validate(raw,BASE)
    name="TEST_ONLY_DO_NOT_APPLY_"+uuid4().hex[:10]+".txt"
    await files.publish(name,raw)
    print(name,len(raw),sha(raw))
    report["test_profile"]={"name":name,"sha256":sha(raw),"length":len(raw)}
    report["result"]="READBACK_OK_NO_JOB"


async def main():
    report={"result":"FAILED"}
    try:
        async with asyncio.timeout(70):
            async with connect("dmtransfer",getpass("Bitvise dmtransfer: ")) as files:
                report["authentication"]="OK"
                await stage(files,report)
    except Exception as e:
        report["error"]=type(e).__name__
        print(type(e).__name__, str(e))
    finally:
        (WORK/"connection.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    if report["result"]=="FAILED":
        raise SystemExit(1)


if __name__=="__main__":
    asyncio.run(main())
