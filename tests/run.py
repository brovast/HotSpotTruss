import tkinter as tk
from tkinter import filedialog, messagebox
import os
import subprocess

class AnsysBatchTool:
    def __init__(self, root):
        self.root = root
        self.root.title("ANSYS批处理工具")
        self.root.geometry("650x500")
        
        # 初始化变量
        self.ansys_path = tk.StringVar()
        self.work_dir = tk.StringVar()
        self.input_file = tk.StringVar(value="apdl_commands.inp")
        self.apdl_dir = tk.StringVar()
        
        # 设置默认值（可选）
        self.ansys_path.set(r"D:\software\ANSYS Inc\v221\ansys\bin\winx64\ansys2022R1.exe")
        self.work_dir.set(r"D:\XMH_PROJECT\PythonProject\YJNY\result")
        self.apdl_dir.set(r"D:\software\ANSYS Inc\v221\ansys\apdl")
        
        # 创建界面
        self.create_widgets()
    
    def create_widgets(self):
        # 主框架
        main_frame = tk.Frame(self.root, padx=10, pady=10)
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # ANSYS路径选择
        tk.Label(main_frame, text="ANSYS可执行路径:").grid(row=0, column=0, sticky='e', pady=5)
        entry_ansys = tk.Entry(main_frame, textvariable=self.ansys_path, width=50)
        entry_ansys.grid(row=0, column=1, padx=5)
        tk.Button(main_frame, text="浏览...", command=lambda: self.select_path(self.ansys_path, is_file=True)).grid(row=0, column=2)
        
        # 工作目录选择
        tk.Label(main_frame, text="工作目录:").grid(row=1, column=0, sticky='e', pady=5)
        entry_work = tk.Entry(main_frame, textvariable=self.work_dir, width=50)
        entry_work.grid(row=1, column=1, padx=5)
        tk.Button(main_frame, text="浏览...", command=lambda: self.select_path(self.work_dir, is_file=False)).grid(row=1, column=2)
        
        # APDL目录选择
        tk.Label(main_frame, text="APDL脚本目录:").grid(row=2, column=0, sticky='e', pady=5)
        entry_apdl = tk.Entry(main_frame, textvariable=self.apdl_dir, width=50)
        entry_apdl.grid(row=2, column=1, padx=5)
        tk.Button(main_frame, text="浏览...", command=lambda: self.select_path(self.apdl_dir, is_file=False)).grid(row=2, column=2)
        
        # 输入文件名
        tk.Label(main_frame, text="输入文件名:").grid(row=3, column=0, sticky='e', pady=5)
        tk.Entry(main_frame, textvariable=self.input_file, width=50).grid(row=3, column=1, padx=5)
        
        # 按钮区域
        btn_frame = tk.Frame(main_frame)
        btn_frame.grid(row=4, column=0, columnspan=3, pady=15)
        tk.Button(btn_frame, text="生成APDL文件", command=self.generate_apdl, width=15).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="执行ANSYS", command=self.run_ansys, width=15, bg='green', fg='white').pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="清除日志", command=self.clear_log, width=15).pack(side=tk.LEFT, padx=5)
        
        # 日志输出
        tk.Label(main_frame, text="执行日志:").grid(row=5, column=0, sticky='sw', pady=5)
        self.log_text = tk.Text(main_frame, height=10, width=70)
        self.log_text.grid(row=6, column=0, columnspan=3)
        
        # 滚动条
        scroll = tk.Scrollbar(main_frame, command=self.log_text.yview)
        scroll.grid(row=6, column=3, sticky='ns')
        self.log_text.config(yscrollcommand=scroll.set)
    
    def select_path(self, path_var, is_file=True):
        """路径选择对话框"""
        initial_dir = os.path.dirname(path_var.get()) if path_var.get() else "/"
        if is_file:
            path = filedialog.askopenfilename(
                title="选择文件",
                initialdir=initial_dir,
                filetypes=[("Executable", "*.exe"), ("All files", "*.*")]
            )
        else:
            path = filedialog.askdirectory(
                title="选择目录",
                initialdir=initial_dir
            )
        if path:
            path_var.set(path)
    
    def generate_apdl(self):
        """生成APDL输入文件"""
        if not all([self.work_dir.get(), self.input_file.get(), self.apdl_dir.get()]):
            messagebox.showerror("错误", "请填写所有路径信息！")
            return
        
        apdl_content = f"""/BATCH
/input,start,ans,'{self.apdl_dir.get()}'
/CWD,'{self.work_dir.get()}'
/FILNAME,{os.path.splitext(self.input_file.get())[0]},0
/GRA,POWER
/GST,ON
/PLO,INFO,3
/GRO,CURL,ON
/CPLANE,1
/REPLOT,RESIZE
WPSTYLE,,,,,,,,0
RESUME
/post1
file,wymin,rst
set,last
*get,LSNUM,active,0,set,lstp
lcdef,1,LSNUM
file,wymax,rst
set,last
lcoper,sub,1
RESWRITE,'diffresult'
FINISH
! /EXIT,NOSAV
"""
        try:
            os.makedirs(self.work_dir.get(), exist_ok=True)
            input_path = os.path.join(self.work_dir.get(), self.input_file.get())
            
            with open(input_path, 'w') as f:
                f.write(apdl_content)
            
            self.log(f"成功生成APDL文件: {input_path}")
            messagebox.showinfo("成功", "APDL文件已生成！")
        except Exception as e:
            self.log(f"生成APDL文件失败: {str(e)}")
            messagebox.showerror("错误", f"生成文件失败: {str(e)}")
    
    def run_ansys(self):
        """执行ANSYS批处理"""
        if not all([self.ansys_path.get(), self.work_dir.get(), self.input_file.get()]):
            messagebox.showerror("错误", "请填写所有路径信息！")
            return
        
        input_path = os.path.join(self.work_dir.get(), self.input_file.get())
        if not os.path.exists(input_path):
            messagebox.showerror("错误", "APDL输入文件不存在，请先生成！")
            return
        
        cmd = [
            self.ansys_path.get(),
            '-b',  # 批处理模式
            '-i', input_path,
            '-o', os.path.join(self.work_dir.get(), 'output.txt')
        ]
        
        self.log("启动ANSYS命令: " + ' '.join(cmd))
        
        try:
            process = subprocess.Popen(
                cmd,
                cwd=self.work_dir.get(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            
            # 实时输出日志
            while True:
                output = process.stdout.readline()
                if output == '' and process.poll() is not None:
                    break
                if output:
                    self.log(output.strip())
            
            return_code = process.poll()
            if return_code == 0:
                self.log("ANSYS执行完成！")
                messagebox.showinfo("成功", "ANSYS批处理执行完成！")
            else:
                error_msg = process.stderr.read()
                self.log(f"ANSYS执行失败，返回码: {return_code}\n错误信息: {error_msg}")
                messagebox.showerror("错误", f"ANSYS执行失败:\n{error_msg}")
        
        except Exception as e:
            self.log(f"执行ANSYS时出错: {str(e)}")
            messagebox.showerror("错误", f"执行ANSYS时出错: {str(e)}")
    
    def log(self, message):
        """向日志框添加消息"""
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.root.update()
    
    def clear_log(self):
        """清除日志内容"""
        self.log_text.delete(1.0, tk.END)

if __name__ == "__main__":
    root = tk.Tk()
    app = AnsysBatchTool(root)
    root.mainloop()