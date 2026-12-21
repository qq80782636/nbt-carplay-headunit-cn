import argparse
import tkinter as tk
from tkinter import ttk, messagebox

import nbt_license


UNLOCK_PASSWORD_SHA256 = '87e4b29bb1bcbe865b3afcaead8b34e74edb9c719bbcd3bb4f7a7e7299cee87b'


def _check_password():
    import sys
    root = tk.Tk()
    root.title('布拉格机器码解码器 · 验证')
    root.geometry('400x190')
    root.configure(bg='white')
    outer = tk.Frame(root, bg='white', padx=24, pady=22)
    outer.pack(fill='both', expand=True)
    tk.Label(outer, text='请输入使用密码', font=('Microsoft YaHei UI', 13, 'bold'),
             bg='white', fg='#17365d').pack(anchor='w')
    pw_var = tk.StringVar()
    pw_entry = tk.Entry(outer, textvariable=pw_var, show='*', font=('Consolas', 13), justify='center')
    pw_entry.pack(fill='x', pady=(10, 10), ipady=6)
    result = {'ok': False}

    def submit():
        import hashlib as _hl
        if _hl.sha256(pw_var.get().strip().lower().encode()).hexdigest() == UNLOCK_PASSWORD_SHA256:
            result['ok'] = True
            root.destroy()
        else:
            messagebox.showerror('密码错误', '密码不正确。')
            pw_var.set('')

    ttk.Button(outer, text='确定', command=submit).pack(fill='x')
    pw_entry.bind('<Return>', lambda e: submit())
    pw_entry.focus_set()
    root.mainloop()
    if not result['ok']:
        sys.exit(1)


def _show_gui():
    root = tk.Tk()
    root.title('布拉格机器码解码器')
    root.geometry('560x430')
    root.minsize(540, 410)
    root.configure(bg='white')
    outer = tk.Frame(root, bg='white', padx=24, pady=22)
    outer.pack(fill='both', expand=True)
    tk.Label(outer, text='激活码生成器', font=('Microsoft YaHei UI', 18, 'bold'),
             bg='white', fg='#17365d').pack(anchor='w')
    tk.Label(outer, text='粘贴对方机器码；可选有效期，以及到期后是否销毁安装器。',
             font=('Microsoft YaHei UI', 10), bg='white', fg='#526579').pack(anchor='w', pady=(6, 8))
    tk.Label(outer, text='抖音 kk80782636 · 关注免费更新',
             font=('Microsoft YaHei UI', 10, 'bold'), bg='white', fg='#a33', justify='left').pack(anchor='w', pady=(0, 12))

    tk.Label(outer, text='对方机器码', font=('Microsoft YaHei UI', 10, 'bold'),
             bg='white', fg='#17365d').pack(anchor='w')
    machine_var = tk.StringVar()
    machine_entry = tk.Entry(outer, textvariable=machine_var, font=('Consolas', 14), justify='center')
    machine_entry.pack(fill='x', pady=(6, 12), ipady=7)

    row = tk.Frame(outer, bg='white')
    row.pack(fill='x', pady=(0, 10))
    tk.Label(row, text='有效期（小时）', font=('Microsoft YaHei UI', 10, 'bold'),
             bg='white', fg='#17365d').pack(side='left')
    hours_var = tk.StringVar(value='24')
    hours_box = ttk.Combobox(row, textvariable=hours_var, width=10,
                             values=('1', '6', '12', '24', '72', '168', '720'), state='normal')
    hours_box.pack(side='right')
    destruct_var = tk.BooleanVar(value=False)
    tk.Checkbutton(outer, text='到期后销毁安装器（不勾选则只是无法使用）',
                   variable=destruct_var, bg='white', fg='#a33',
                   font=('Microsoft YaHei UI', 10, 'bold'), anchor='w').pack(fill='x', pady=(0, 10))

    result_var = tk.StringVar()
    result_entry = tk.Entry(outer, textvariable=result_var, font=('Consolas', 14), justify='center')
    result_entry.pack(fill='x', pady=(4, 8), ipady=7)
    result_entry.configure(state='readonly')
    expiry_var = tk.StringVar(value='输入机器码后生成激活码')
    tk.Label(outer, textvariable=expiry_var, font=('Microsoft YaHei UI', 9),
             bg='white', fg='#7a8794').pack(anchor='w', pady=(0, 10))

    def generate():
        try:
            hours = int(hours_var.get())
            if hours < 1 or hours > 8760:
                raise ValueError()
        except Exception:
            messagebox.showerror('有效期错误', '有效期请填 1–8760 小时。')
            return
        try:
            code, expiry = nbt_license.make_activation(machine_var.get(), hours=hours,
                                                       selfdestruct=destruct_var.get())
        except Exception:
            messagebox.showerror('缺少机器码', '请粘贴对方的机器码。')
            return
        result_var.set(code)
        mode = '，到期后销毁安装器' if destruct_var.get() else '，到期后无法使用'
        expiry_var.set('有效期至：' + nbt_license_time(expiry) + mode)
        root.clipboard_clear()
        root.clipboard_append(code)

    def copy_result():
        if result_var.get():
            root.clipboard_clear()
            root.clipboard_append(result_var.get())
            messagebox.showinfo('已复制', '激活码已复制。')

    buttons = tk.Frame(outer, bg='white')
    buttons.pack(fill='x')
    ttk.Button(buttons, text='生成并复制', command=generate).pack(side='left', fill='x', expand=True, padx=(0, 6))
    ttk.Button(buttons, text='复制激活码', command=copy_result).pack(side='left', fill='x', expand=True)
    machine_entry.focus_set()
    root.mainloop()


def nbt_license_time(ts):
    import time
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(ts))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Generate an activation code')
    parser.add_argument('machine', nargs='?', help='machine code')
    parser.add_argument('--hours', type=int, default=24)
    parser.add_argument('--self-destruct', action='store_true')
    args = parser.parse_args(argv)
    if not args.machine:
        _check_password()
        _show_gui()
        return
    code, expiry = nbt_license.make_activation(args.machine, hours=args.hours,
                                               selfdestruct=args.self_destruct)
    print(code)
    print('expires:', nbt_license_time(expiry))


if __name__ == '__main__':
    main()
