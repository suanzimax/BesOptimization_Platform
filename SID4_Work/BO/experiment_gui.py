"""Chinese desktop front end for the existing SID4 experiment controller."""

import os

import asyncio
import math
import queue
import re
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import experiment
from sid4_profile import decode

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[name] = "1"

ROOT = experiment.ROOT
BG, PAPER, NAVY, INK, SUB = "#eff3f7", "#ffffff", "#12263c", "#142c44", "#50647a"
BLUE, TEAL, RED, MINT, LINE = "#1555b0", "#067362", "#ac391e", "#e2f5ed", "#dee6ed"
FONT = "Microsoft YaHei UI"
MODES = {
    "demo": ("离线演练", "模拟加载及结果录入", "开始演练", TEAL),
    "preview": ("实机预览", "核对右侧计划面形", "选择面形 TXT", BLUE),
    "apply": ("正式实验", "连接设备并执行加载", "设置实验场次", RED),
}
HELP = {
    "demo": "使用历史训练表生成推荐文件。全程模拟，不连接设备，数据单独保存。",
    "preview": "先在 Win7 开启 PREVIEW。将选中的 TXT 加载到右侧并逐项核对，不执行 Apply。",
    "apply": "仅限已通过实机验收的设备。Win7 需开启 APPLY，核验后会实际改变镜面。",
}
STEPS = ("生成面形", "传输文件", "核验加载", "录入结果")


def label(parent, text="", size=11, color=INK, bold=False, **kw):
    bg = kw.pop("bg", parent.cget("bg"))
    return tk.Label(
        parent,
        text=text,
        fg=color,
        bg=bg,
        anchor="w",
        justify="left",
        font=(FONT, -size, "bold" if bold else "normal"),
        **kw,
    )


def button(parent, text, cmd, bg="#e9f0f7", fg=INK, size=14):
    return tk.Button(
        parent,
        text=text,
        command=cmd,
        font=(FONT, -size, "bold"),
        relief="flat",
        bd=0,
        bg=bg,
        fg=fg,
        padx=15,
        pady=9,
        activebackground="#d2e1f1",
        activeforeground=INK,
        disabledforeground="#8a9bae",
        cursor="hand2",
    )


def readings(text):
    try:
        vals = [float(x) for x in re.split(r"[\s,，]+", text.strip()) if x]
        if 1 <= len(vals) <= 1000 and all(math.isfinite(x) and x >= 0 for x in vals):
            return vals
    except ValueError:
        pass
    raise ValueError("请输入非负质子数，例如 12500000。多发请用空格分隔。")


def choose(parent, title, ext):
    path = filedialog.askopenfilename(
        parent=parent, title=title, filetypes=[(ext.upper() + " 文件", "*." + ext)]
    )
    return Path(path) if path else None


class Setup(simpledialog.Dialog):
    def body(self, parent):
        self.seed = self.profile = None
        parent.configure(bg=PAPER, padx=18, pady=12)
        label(parent, "正式实验", 20, RED, True).pack(fill="x")
        label(parent, "选已有场次可继续录入。新场次请填写名称并选择训练表。", 14).pack(
            pady=8
        )
        label(parent, "场次名称    英文、数字、短横线或下划线", 14, SUB).pack(fill="x")
        names = sorted(
            p.parent.name[4:]
            for p in (ROOT / "runs").glob("run-*/rounds.sqlite")
            if not p.parent.name.startswith("run-preview-")
        )
        self.run = ttk.Combobox(parent, values=names, font=(FONT, -16))
        self.run.pack(fill="x", pady=(4, 14))
        self.table = button(parent, "选择训练表 CSV", self.csv)
        self.table.pack(fill="x")
        self.start = button(parent, "首轮由算法推荐   ·   可改选 TXT", self.txt)
        self.start.pack(fill="x", pady=9)
        label(
            parent, "本次最多几轮    每轮均等待录入，可随时暂停在录入页", 14, SUB
        ).pack(fill="x")
        self.limit = tk.Spinbox(parent, from_=1, to=100, font=(FONT, -16))
        self.limit.delete(0, "end")
        self.limit.insert(0, "20")
        self.limit.pack(fill="x", pady=5)
        return self.run

    def buttonbox(self):
        button(self, "取消", self.cancel).pack(side="right", padx=12, pady=10)
        button(self, "继续核对", self.ok, RED, PAPER).pack(side="right")
        self.bind("<Escape>", self.cancel)

    def csv(self):
        self.seed = choose(self, "选择本场训练表", "csv")
        self.table.config(text=self.seed.name[:38] if self.seed else "选择训练表 CSV")

    def txt(self):
        self.profile = choose(self, "选择本场已核准的首轮面形", "txt")
        self.start.config(
            text=self.profile.name[:38]
            if self.profile
            else "首轮由算法推荐   ·   可改选 TXT"
        )

    def validate(self):
        name, count = self.run.get().strip(), self.limit.get()
        if not re.fullmatch("[a-zA-Z0-9_-]{1,48}", name) or name.lower().startswith(
            "preview-"
        ):
            msg = "请填写 1 至 48 位场次名，不能以 preview- 开头。"
        elif not re.fullmatch("[0-9]{1,3}", count) or not 1 <= int(count) <= 100:
            msg = "轮数应在 1 到 100 之间。"
        elif (
            not self.seed
            and not (ROOT / "runs" / ("run-" + name) / "rounds.sqlite").is_file()
        ):
            msg = "首次建立场次需要训练表。"
        else:
            self.result = (name, int(count), self.seed, self.profile)
            return True
        messagebox.showwarning("检查场次", msg, parent=self)
        return False


class Channel:
    """Only plain values cross the boundary between Tk and the worker."""

    def __init__(self):
        self.events = queue.Queue()
        self.replies = queue.Queue()
        self.stop_view = threading.Event()

    def emit(self, tag, data=None):
        self.events.put((tag, data))

    def ask(self, prompt):
        self.emit("ask", prompt)
        return self.replies.get() or ""

    def login(self):
        self.emit("password")
        password = self.replies.get()
        if not password:
            raise ValueError("已取消连接。")
        return "dmtransfer", password

    async def measure(self, n):
        self.emit("measure", n)
        vals = await asyncio.to_thread(self.replies.get)
        if vals is None:
            self.emit("paused", "已暂停。本轮尚未录入，保留当前记录。")
        return vals

    async def auxiliary(self, action):
        from sid4_link import connect, probe

        if action == "probe":
            await probe(*self.login())
            self.emit("probe_ok")
            return
        from mirror_view import Fresh, MAX_PACKET, STATES, unpack

        async with connect(*self.login()) as files:
            fresh = Fresh()
            end = asyncio.get_running_loop().time() + 7200
            while (
                not self.stop_view.is_set() and asyncio.get_running_loop().time() < end
            ):
                raw = await asyncio.wait_for(files.read("mirror.view", MAX_PACKET), 4)
                if not raw:
                    fresh = Fresh()
                    self.emit(
                        "frame", ("未收到画面，请检查 Win7 上的 SID4_View。", None)
                    )
                else:
                    sid, seq, status, _, data = unpack(raw)
                    live = fresh.update(sid, seq, asyncio.get_running_loop().time())
                    self.emit(
                        "frame",
                        (
                            STATES[status] if live else "等待连续新帧",
                            data if live else None,
                        ),
                    )
                await asyncio.sleep(0.8)

    def worker(self, task):
        try:
            asyncio.run(
                self.auxiliary(task) if isinstance(task, str) else experiment.main(task)
            )
        except Exception as ex:
            self.emit("error", str(ex) or type(ex).__name__)
        finally:
            self.emit("finished")


def settings(mode, ui):
    return SimpleNamespace(
        mode=mode,
        ui=ui,
        run=None,
        seed=None,
        profile=None,
        folder=None,
        precise=False,
        manual=True,
        watch=False,
        wait=600,
        rounds=100 if mode == "demo" else 1,
    )


class Panel:
    def __init__(self, root):
        self.root = root
        self.task = self.directory = self.path = self.data = self.viewer = None
        self.waiting = self.paused = self.failed = self.last = False
        self.mode = "demo"
        root.title("SID4  ·  面形实验台")
        root.configure(bg=BG)
        root.geometry("1060x732")
        root.minsize(990, 680)
        root.protocol("WM_DELETE_WINDOW", self.close)
        top = tk.Frame(root, bg=NAVY, padx=25, pady=15)
        top.pack(fill="x")
        label(top, "SID4    面形实验台", 23, PAPER, True).pack(side="left")
        self.tools = []
        for name, mode in (("查看镜控画面", "view"), ("检测文件连接", "probe")):
            b = button(top, name, lambda m=mode: self.launch(m), "#25405a", PAPER)
            b.pack(side="right", padx=4)
            self.tools.append(b)
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=23, pady=20)
        left = tk.Frame(body, bg=BG, width=211)
        left.pack(side="left", fill="y", padx=(0, 18))
        left.pack_propagate(False)
        label(left, "实验模式", 15, SUB, True).pack(fill="x", pady=(6, 12))
        self.modes = {}
        for key, (name, desc, _, _) in MODES.items():
            b = button(left, name + "\n" + desc, lambda m=key: self.select(m), size=15)
            b.config(anchor="w", justify="left", pady=16, padx=18)
            b.pack(fill="x", pady=(0, 9))
            self.modes[key] = b
        self.archive = button(left, "浏览历史场次", self.browse, PAPER)
        self.archive.pack(fill="x", side="bottom")
        self.link = label(left, "文件连接尚未检测", 14, SUB, wraplength=205)
        self.link.pack(fill="x", side="bottom", pady=14)
        main = tk.Frame(body, bg=BG)
        main.pack(side="left", expand=True, fill="both")
        card = tk.Frame(main, bg=PAPER, padx=23, pady=17)
        card.pack(fill="x")
        row = tk.Frame(card, bg=PAPER)
        row.pack(fill="x")
        self.title = label(row, size=24, bold=True)
        self.title.pack(side="left")
        self.badge = label(row, size=14, bold=True, padx=12, pady=5)
        self.badge.pack(side="right")
        self.help = label(card, size=14, color=SUB, wraplength=645)
        self.help.pack(fill="x", pady=(7, 12))
        strip = tk.Frame(card, bg=PAPER)
        strip.pack(fill="x")
        self.steps = []
        for i, name in enumerate(STEPS):
            cell = label(strip, f" {i + 1}   {name}", 14, SUB, True, pady=9, padx=6)
            cell.pack(side="left", expand=True, fill="x", padx=2)
            self.steps.append(cell)
        self.status = label(card, size=17, bold=True, wraplength=645)
        self.status.pack(fill="x", pady=(17, 10))
        actions = tk.Frame(card, bg=PAPER)
        actions.pack(fill="x")
        self.primary = button(actions, "", self.start, size=16)
        self.primary.pack(side="left")
        self.txt = button(actions, "查看本轮 TXT", self.inspect)
        self.txt.pack(side="left", padx=10)
        self.folder = button(actions, "打开场次文件夹", self.open_folder)
        self.folder.pack(side="left")
        entry = tk.Frame(main, bg=PAPER, padx=23, pady=15)
        entry.pack(fill="x", pady=13)
        self.caption = label(entry, "本轮质子数（个）", 17, bold=True)
        self.caption.pack(fill="x")
        line = tk.Frame(entry, bg=PAPER)
        line.pack(fill="x", pady=9)
        self.input = tk.Entry(
            line,
            font=("Consolas", -21),
            relief="flat",
            highlightthickness=1,
            highlightbackground="#bbcbd7",
            highlightcolor=BLUE,
            disabledbackground=BG,
        )
        self.input.pack(side="left", fill="x", expand=True, ipady=7)
        self.input.bind("<Return>", lambda e: self.submit())
        self.submit_btn = button(line, "记录并推荐下一轮", self.submit, TEAL, PAPER, 15)
        self.submit_btn.pack(side="left", padx=9)
        self.pause = button(line, "暂停", self.pause_run)
        self.pause.pack(side="right")
        self.note = label(entry, size=14, color=SUB)
        self.note.pack(fill="x")
        activity = tk.Frame(main, bg=PAPER, padx=23, pady=12)
        activity.pack(fill="both", expand=True)
        self.heading = label(activity, "本次记录", 16, bold=True)
        self.heading.pack(fill="x")
        scroll = ttk.Scrollbar(activity)
        scroll.pack(side="right", fill="y")
        self.log = tk.Text(
            activity,
            font=(FONT, -14),
            height=4,
            relief="flat",
            fg=SUB,
            spacing1=4,
            wrap="word",
            yscrollcommand=scroll.set,
            state="disabled",
        )
        self.log.pack(fill="both", expand=True)
        scroll.config(command=self.log.yview)
        self.select("demo")
        root.after(80, self.poll)

    def write(self, text, clear=False):
        self.log.config(state="normal")
        if clear:
            self.log.delete("1.0", "end")
        self.log.insert(
            "end", datetime.now().strftime("%H:%M:%S") + "    " + text + "\n"
        )
        self.log.see("end")
        self.log.config(state="disabled")

    def step(self, current):
        for i, w in enumerate(self.steps):
            w.config(
                bg=MINT if i < current else NAVY if i == current else BG,
                fg=TEAL if i < current else PAPER if i == current else SUB,
            )

    def ready(self, enabled):
        self.waiting = enabled
        for w in (self.input, self.submit_btn, self.pause):
            w.config(state="normal" if enabled else "disabled")
        self.submit_btn.config(bg=TEAL if enabled else BG)
        self.note.config(
            text="例如 12500000，多发用空格隔开，按回车提交。"
            if enabled
            else "加载核验通过后方可录入。"
            if self.mode != "preview"
            else "预览不记录实验数据。",
            fg=SUB,
        )
        if enabled:
            self.input.focus_set()

    def select(self, mode):
        if self.task:
            return
        self.mode = mode
        self.path = self.directory = self.data = None
        name, _, action, color = MODES[mode]
        for key, btn in self.modes.items():
            btn.config(
                bg=color if key == mode else PAPER, fg=PAPER if key == mode else INK
            )
        self.title.config(text=name)
        self.badge.config(
            text={
                "demo": "模拟 · 不连接设备",
                "preview": "只加载右侧",
                "apply": "会实际改变镜面",
            }[mode],
            bg=MINT if mode == "demo" else "#fff2e6",
            fg=color,
        )
        self.help.config(text=HELP[mode])
        self.primary.config(text=action, bg=color, fg=PAPER)
        self.pause.config(text="结束演练" if mode == "demo" else "暂停")
        self.caption.config(
            text="模拟质子数（个）" if mode == "demo" else "本轮质子数（个）"
        )
        self.steps[0].config(
            text=" 1   选择面形" if mode == "preview" else " 1   生成面形"
        )
        self.steps[3].config(
            text=" 4   预览完成" if mode == "preview" else " 4   录入结果"
        )
        self.status.config(text="下一步    " + action, fg=INK)
        self.heading.config(text="本次记录")
        self.write(HELP[mode], True)
        self.step(0)
        self.ready(False)
        self.update_buttons()

    def update_buttons(self):
        for b in [*self.tools, self.primary, *self.modes.values()]:
            b.config(state="disabled" if self.task else "normal")
        self.primary.config(bg=BG if self.task else MODES[self.mode][3])
        self.txt.config(state="normal" if self.path else "disabled")
        self.folder.config(
            state="normal" if self.directory and self.directory.exists() else "disabled"
        )

    def browse(self):
        folder = ROOT / ("replays" if self.mode == "demo" else "runs")
        os.startfile(folder if folder.is_dir() else ROOT)

    def open_folder(self):
        if self.directory and self.directory.is_dir():
            os.startfile(self.directory)

    def inspect(self):
        if not self.data:
            return
        win = tk.Toplevel(self.root, bg=PAPER, padx=21, pady=16)
        win.title("本轮推荐面形")
        label(
            win, self.title.cget("text") + "    /    52 通道目标值", 19, bold=True
        ).pack(fill="x")
        label(win, self.path.name, 14, SUB).pack(fill="x", pady=8)
        grid = tk.Frame(win, bg=PAPER)
        grid.pack()
        for i, v in enumerate(decode(self.data)[1]):
            label(
                grid,
                f"{i + 1:02}     {v:>6}",
                14,
                bold=True,
                bg=MINT if i < 10 else BG,
                width=14,
                padx=8,
                pady=4,
            ).grid(row=i // 4, column=i % 4, padx=2, pady=2)
        label(
            win, "绿色为前 10 个可调通道。这里展示目标文件，不能证明镜体响应。", 14, SUB
        ).pack(pady=8)
        button(win, "打开场次文件夹", lambda p=self.path.parent: os.startfile(p)).pack(
            side="left"
        )
        button(win, "关闭", win.destroy).pack(side="right")

    def start(self):
        if self.task:
            return
        opts = settings(self.mode, Channel())
        if self.mode == "apply":
            answer = Setup(self.root, "正式实验设置").result
            if not answer:
                return
            opts.run, opts.rounds, opts.seed, opts.profile = answer
        elif self.mode == "preview":
            opts.profile = choose(self.root, "选择已批准的 Set-up 面形", "txt")
            if not opts.profile or not messagebox.askokcancel(
                "实机预览",
                f"将 {opts.profile.name} 加载到 Win7 右侧计划区。\n不执行 Apply。",
                parent=self.root,
            ):
                return
        self.select(self.mode)
        self.launch(opts)

    def launch(self, task):
        if self.task:
            return
        self.ui = Channel() if isinstance(task, str) else task.ui
        self.task = task if isinstance(task, str) else task.mode
        self.paused = self.failed = False
        self.update_buttons()
        if isinstance(task, str):
            self.link.config(text="正在连接 Win7…", fg=SUB)
        else:
            self.status.config(text="正在准备场次…")
        threading.Thread(target=self.ui.worker, args=(task,), daemon=True).start()

    def submit(self):
        if not self.waiting:
            return
        try:
            vals = readings(self.input.get())
        except ValueError as ex:
            self.note.config(text=str(ex), fg=RED)
            return
        self.input.delete(0, "end")
        self.ready(False)
        self.status.config(text="正在保存本轮数据…")
        self.ui.replies.put(vals)

    def pause_run(self):
        if self.waiting:
            self.input.delete(0, "end")
            self.ready(False)
            self.ui.replies.put(None)

    def close(self):
        if self.waiting:
            self.pause_run()
        if self.task:
            if self.task == "view":
                self.ui.stop_view.set()
            self.write("正在等待当前操作结束，请稍后再关闭。")
            return
        self.root.destroy()

    def frame(self, info):
        if self.ui.stop_view.is_set():
            return
        from PIL import Image, ImageTk
        import io

        if not self.viewer:
            self.viewer = tk.Toplevel(self.root, bg=NAVY)
            self.viewer.title("SID4  ·  只读镜控画面")
            self.viewer.geometry("860x650")
            self.viewer.protocol("WM_DELETE_WINDOW", self.ui.stop_view.set)
            self.view_label = label(self.viewer, size=16, color=PAPER, pady=12, padx=12)
            self.view_label.pack(fill="x")
            self.picture = tk.Label(self.viewer, bg=NAVY)
            self.picture.pack(expand=True)
        status, raw = info
        self.view_label.config(text=status)
        photo = None
        if raw:
            with Image.open(io.BytesIO(raw), formats=["PNG"]) as img:
                img.thumbnail((840, 580))
                photo = ImageTk.PhotoImage(img)
        self.picture.config(image=photo or "")
        self.picture.image = photo

    def event(self, tag, data):
        aux = self.task in ("view", "probe")
        if tag == "ask":
            self.ui.replies.put(
                simpledialog.askstring("请核对实验条件", data, parent=self.root)
            )
        elif tag == "password":
            self.ui.replies.put(
                simpledialog.askstring(
                    "连接 Win7",
                    "请输入 dmtransfer 的密码。本次连接结束后不保存。",
                    show="*",
                    parent=self.root,
                )
            )
        elif tag == "frame":
            self.link.config(text="只读观察中", fg=TEAL)
            self.frame(data)
        elif tag == "probe_ok":
            self.link.config(text="文件传输及回读通过", fg=TEAL)
            self.write("文件传输及回读通过。尚未核验设备加载。")
        elif tag == "directory":
            self.directory = data
            self.heading.config(text="本次记录    /    " + data.name)
        elif tag == "profile":
            n, self.path, self.data, self.last = data
            self.title.config(text=f"{MODES[self.mode][0]}    /    第 {n} 轮")
            self.write(f"第 {n} 轮面形已保存    " + self.path.name)
            self.step(1)
            self.update_buttons()
        elif tag == "progress":
            if data == "preparing":
                self.step(0)
                self.path = self.data = None
                self.update_buttons()
                self.status.config(text="准备本轮面形，请稍候…")
                return
            self.step(1 if data == "bytes_verified" else 2)
            msg = ("模拟 · " if self.mode == "demo" else "") + experiment.STATES[data]
            self.status.config(text=msg)
            self.write(msg)
        elif tag == "measure":
            self.step(3)
            self.status.config(
                text=("模拟核验通过" if self.mode == "demo" else "软件回读通过")
                + f"    请录入第 {data} 轮结果",
                fg=TEAL,
            )
            self.submit_btn.config(
                text="记录并结束" if self.last else "记录并推荐下一轮"
            )
            self.ready(True)
        elif tag == "recorded":
            n, vals = data
            self.write(
                f"第 {n} 轮已记录 {len(vals)} 发    平均质子数 {sum(vals) / len(vals):,.6g} 个"
            )
        elif tag == "paused":
            self.paused = True
            if self.mode == "demo":
                data = "演练已结束，已提交的数据保存在演练文件夹。"
            self.status.config(text=data, fg=SUB)
            self.write(data)
        elif tag == "error":
            self.failed = True
            self.write("已停止    " + data)
            if aux:
                self.link.config(text="连接已停止", fg=RED)
            else:
                self.status.config(text="操作已停止，请查看下方记录", fg=RED)
            if self.mode != "demo" and not aux:
                self.write("如果加载状态不明，请先核对 SID4，不要重复提交。")
        elif tag == "finished":
            if self.viewer:
                self.viewer.destroy()
                self.viewer = None
            if not self.failed and self.task == "view":
                self.link.config(text="只读观察已结束")
            if not aux and not self.failed and not self.paused:
                self.step(4)
                self.status.config(
                    text="右侧 52 个值核验通过，未执行 Apply"
                    if self.mode == "preview"
                    else "本次实验已结束，数据已保存",
                    fg=TEAL,
                )
            if not aux and self.mode == "demo":
                self.primary.config(text="新建演练")
            self.task = None
            self.update_buttons()

    def poll(self):
        try:
            while self.task:
                self.event(*self.ui.events.get_nowait())
        except queue.Empty:
            pass
        finally:
            self.root.after(80, self.poll)


if __name__ == "__main__":
    window = tk.Tk()
    app = Panel(window)
    window.mainloop()
