-- Lite Viewer：接收访达 / 程序坞的打开请求，交给 render.sh 生成页面并在浏览器中打开

on run
	set res to POSIX path of (path to resource "viewer.html")
	do shell script "open -b com.google.Chrome " & quoted form of res & " || open " & quoted form of res
end run

on open theItems
	repeat with f in theItems
		renderFile(POSIX path of f)
	end repeat
end open

-- Markdown 里指向其他文档的相对链接会改写成 liteviewer://open?path=<编码后的绝对路径>
on open location theURL
	set marker to "path="
	set i to offset of marker in theURL
	if i = 0 then return
	set encoded to text (i + (length of marker)) thru -1 of theURL
	set p to do shell script "printf '%s' " & quoted form of encoded & " | /usr/bin/perl -pe 's/%([0-9A-Fa-f]{2})/chr(hex($1))/ge'"
	renderFile(p)
end open location

on renderFile(p)
	if p ends with "/" then return
	set script_ to POSIX path of (path to resource "render.sh")
	do shell script "/bin/bash " & quoted form of script_ & " " & quoted form of p
end renderFile
