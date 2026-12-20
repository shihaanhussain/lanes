import sys,os,tempfile,tkinter as tk
from tkinter import ttk
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,sys.argv[1])
with tempfile.TemporaryDirectory(dir=Path.cwd(),ignore_cleanup_errors=True) as d:
    os.environ.update(LANES_HOME=d,LANES_DB=str(Path(d)/"test.db"))
    import thermal_panel as f
    root=tk.Tk()
    root.withdraw()
    with patch.object(f,"read_tables",return_value=[("First",[(30,0),(50,72),(80,100)]),("Second",[(25,15),(45,40)])]):
        f.show_tables(root)
        dialog=root.winfo_children()[0]
        dialog.withdraw()
        frame=dialog.winfo_children()[0]
        fields=frame.winfo_children()
        combo=next(item for item in fields if isinstance(item,ttk.Combobox))
        canvas=next(item for item in fields if isinstance(item,tk.Canvas))
        def points():
            return sum(canvas.type(item)=="oval" for item in canvas.find_all())
        assert points()==3
        combo.current(1)
        combo.event_generate("<<ComboboxSelected>>")
        root.update()
        assert points()==2
        print("PASS read-only curve drawing and table selection on two synthetic firmware tables")
        root.destroy()
