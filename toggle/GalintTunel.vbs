' Tunel do GALINT (Cloudflare) sem janela nenhuma (01/12/2026).
' Pedido do usuario: "fechei o tunel sem querer! tem como ele ficar aberto junto com os outros e oculto?".
' A tarefa "GALINT - tunel" (scripts\instalar-tunel.ps1 -Tarefa) roda este arquivo no logon. O cloudflared abre
' escondido (0) e o script espera por ele (True): se ele cair, a tarefa termina com erro e o Windows religa em 1 minuto.
' O botao do GALINT (toggle\GalintControle.ps1) tambem religa a tarefa quando liga o GALINT publicado.
Option Explicit
Dim sh, fso, raiz, perfil, cloudflared, config, registro, comando
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
raiz = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
perfil = sh.ExpandEnvironmentStrings("%USERPROFILE%")
cloudflared = perfil & "\GiteaServer\tunnel\cloudflared.exe"
config = perfil & "\.cloudflared\galint.yml"
registro = raiz & "\log\tunel.log"
comando = """" & cloudflared & """ tunnel --config """ & config & """ --logfile """ & registro & """ run galint"
WScript.Quit sh.Run(comando, 0, True)
