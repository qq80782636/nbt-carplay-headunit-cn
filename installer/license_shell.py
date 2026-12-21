import os
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import ttk, messagebox

import nbt_license

INNER_EXE = 'inner-installer.exe'
TITLE = '布拉格无线CarPlay安装器 · 限时授权'


def resource_path(name):
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def launch_inner():
    src = resource_path(INNER_EXE)
    target_dir = tempfile.mkdtemp(prefix='nbt-carplay-w3a-')
    target = os.path.join(target_dir, 'nbt-carplay-installer.exe')
    shutil.copyfile(src, target)
    subprocess.Popen([target])


def expiry_text(ts):
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(ts))


def schedule_self_delete():
    if sys.platform != 'win32':
        return
    exe = os.path.abspath(sys.executable)
    command = 'cmd.exe /c "ping 127.0.0.1 -n 3 >nul & del /f /q ""%s"""' % exe
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    subprocess.Popen(command, shell=True, creationflags=flags)


def main():
    status, expiry, destruct = nbt_license.load_license()
    if status == 'valid':
        launch_inner()
        return
    if status == 'expired' and destruct:
        hidden = tk.Tk()
        hidden.withdraw()
        messagebox.showwarning('授权已到期', '授权已到期，本安装器将按发行设置自毁。')
        hidden.destroy()
        schedule_self_delete()
        return

    root = tk.Tk()
    root.title(TITLE)
    root.geometry('520x380')
    root.minsize(500, 360)
    root.configure(bg='white')

    outer = tk.Frame(root, bg='white', padx=24, pady=20)
    outer.pack(fill='both', expand=True)
    tk.Label(outer, text='群内临时授权版', font=('Microsoft YaHei UI', 17, 'bold'),
             bg='white', fg='#17365d').pack(anchor='w')
    intro = '激活码有时效，过期需重新获取。抖音 kk80782636 · 关注免费更新。'
    if status == 'expired' and expiry:
        intro = '上次授权已于 %s 到期，请输入新的激活码。' % expiry_text(expiry)
    tk.Label(outer, text=intro, font=('Microsoft YaHei UI', 10), bg='white',
             fg='#a33' if status == 'expired' else '#526579').pack(anchor='w', pady=(6, 18))

    tk.Label(outer, text='你的机器码（发给我获取激活码）', font=('Microsoft YaHei UI', 10, 'bold'),
             bg='white', fg='#17365d').pack(anchor='w')
    machine_var = tk.StringVar(value=nbt_license.machine_code())
    machine_entry = tk.Entry(outer, textvariable=machine_var, font=('Consolas', 15), justify='center')
    machine_entry.pack(fill='x', pady=(6, 8), ipady=7)
    machine_entry.configure(state='readonly')

    def copy_machine():
        root.clipboard_clear()
        root.clipboard_append(machine_var.get())
        messagebox.showinfo('已复制', '机器码已复制，发给我获取激活码。')

    ttk.Button(outer, text='复制机器码', command=copy_machine).pack(fill='x', pady=(0, 10))

    tk.Label(outer, text='激活码', font=('Microsoft YaHei UI', 10, 'bold'),
             bg='white', fg='#17365d').pack(anchor='w')
    code_var = tk.StringVar()
    code_entry = tk.Entry(outer, textvariable=code_var, font=('Consolas', 13), justify='center')
    code_entry.pack(fill='x', pady=(6, 8), ipady=7)

    def activate():
        result, until, code_destruct = nbt_license.activation_details(machine_var.get(), code_var.get())
        if result != 'valid':
            if result == 'expired':
                messagebox.showerror('激活码已过期', '这个激活码已经超过有效期，请重新获取。')
            else:
                messagebox.showerror('激活码错误', '激活码和这台电脑的机器码不匹配，请核对后再试。')
            return
        nbt_license.save_license(machine_var.get(), code_var.get())
        extra = '\n到期后安装器将自毁。' if code_destruct else '\n到期后安装器将无法使用。'
        messagebox.showinfo('激活成功', '有效期至：' + expiry_text(until) + extra)
        root.destroy()
        launch_inner()

    ttk.Button(outer, text='激活并打开安装器', command=activate).pack(fill='x', pady=(4, 8))
    tk.Label(outer, text='说明：群内免费防转发外壳；激活码不绑定电脑，按时间失效。',
             font=('Microsoft YaHei UI', 9), bg='white', fg='#7a8794').pack(anchor='w')
    code_entry.focus_set()
    root.mainloop()


if __name__ == '__main__':
    main()
