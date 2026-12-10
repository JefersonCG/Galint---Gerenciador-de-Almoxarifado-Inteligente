// Gerenciador de Uploads NF (09/12/2026): instalador, atalho e desinstalador do Upload NF do GALINT num .exe só.
//
// Pedido do usuário: o Upload NF instalado "junto após o instalador do galintremote", para funcionar "caso a internet
// caia quando estivermos em rede" e "mesmo sem rede local instalar assim mesmo"; depois: "quero que ele instale com o
// nome de gerenciador de uploads NF consegue modificar a cara do instalador pra ficar amigavel?".
//
// - Rodado de fora da pasta instalada: a janela do instalador (escolher → instalando → pronto), sem pedir
//   administrador. Copia este .exe para %LOCALAPPDATA%\Programs\Gerenciador de Uploads NF, cria os atalhos (Área de
//   Trabalho e Menu Iniciar) e a entrada em "Aplicativos instalados".
// - O acesso remoto GalintRemote (se veio embutido pelo construir.ps1) aparece como opção, com o nome dele, e só ele
//   pede a permissão do Windows (o agente roda com -fullinstall).
// - Rodado da pasta instalada (o atalho): abre o Upload NF na janela de app do Chrome/Edge, pela rede
//   (http://10.0.0.245:5000) quando ela responde, senão pela internet. A tela de login abre na caixa com ?abrir=upload.
// - /desinstalar: tira os atalhos, a entrada e a pasta (o GalintRemote fica; ele tem a desinstalação dele).
// - /previa <png> <inicio|instalando|pronto>: desenha a janela num PNG (conferência da cara sem abrir na tela).
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.ServiceProcess;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Gerenciador de Uploads NF")]
[assembly: AssemblyDescription("Gerenciador de Uploads NF")]
[assembly: AssemblyCompany("GALINT")]
[assembly: AssemblyProduct("Gerenciador de Uploads NF")]
[assembly: AssemblyCopyright("GALINT")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

namespace GalintUploadsNf
{
    static class Programa
    {
        public const string Nome = "Gerenciador de Uploads NF";
        public const string Versao = "1.0.0";
        public const string Rede = "http://10.0.0.245:5000";
        public const string Internet = "https://galint-almoxarifado.com.br";
        public const string Caminho = "/auth/login?abrir=upload";
        public const string ChaveDesinstalar = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\GerenciadorUploadsNF";

        public static string Pasta { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", Nome); } }
        public static string ExeInstalado { get { return Path.Combine(Pasta, "GerenciadorUploadsNF.exe"); } }
        public static string AtalhoAreaDeTrabalho { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), Nome + ".lnk"); } }
        public static string AtalhoMenuIniciar { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), Nome + ".lnk"); } }

        [STAThread]
        static int Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            string modo = args.Length > 0 ? args[0].Trim().ToLowerInvariant() : "";
            if (modo == "/previa" && args.Length >= 3) return JanelaInstalador.Previa(args[1], args[2]);
            if (modo == "/desinstalar") return Desinstalar();
            bool instalado = MesmoArquivo(Application.ExecutablePath, ExeInstalado);
            if (modo == "/abrir" || (instalado && modo != "/instalar"))
            {
                Application.Run(new JanelaAbrindo());
                return 0;
            }
            Application.Run(new JanelaInstalador());
            return 0;
        }

        public static bool MesmoArquivo(string a, string b)
        {
            try { return string.Equals(Path.GetFullPath(a), Path.GetFullPath(b), StringComparison.OrdinalIgnoreCase); }
            catch (Exception) { return false; }
        }

        // Endereço do Upload NF: a rede quando o GALINT dela responde (funciona sem internet), senão a internet.
        public static string Endereco()
        {
            return (Responde(Rede + "/auth/login", 1500) ? Rede : Internet) + Caminho;
        }

        static bool Responde(string url, int ms)
        {
            try
            {
                var pedido = (HttpWebRequest)WebRequest.Create(url);
                pedido.Timeout = ms;
                pedido.ReadWriteTimeout = ms;
                pedido.AllowAutoRedirect = false;
                pedido.Proxy = null;
                using (var resposta = (HttpWebResponse)pedido.GetResponse()) return (int)resposta.StatusCode < 500;
            }
            catch (WebException erro)
            {
                var resposta = erro.Response as HttpWebResponse;
                return resposta != null && (int)resposta.StatusCode < 500;
            }
            catch (Exception) { return false; }
        }

        public static void AbrirNoNavegador(string endereco)
        {
            string navegador = Navegador();
            if (navegador != null)
            {
                try
                {
                    Process.Start(new ProcessStartInfo(navegador, "--app=\"" + endereco + "\" --window-size=1200,860") { UseShellExecute = false });
                    return;
                }
                catch (Exception) { }
            }
            Process.Start(endereco);
        }

        static string Navegador()
        {
            foreach (string nome in new[] { "chrome.exe", "msedge.exe" })
            {
                foreach (RegistryKey raiz in new[] { Registry.CurrentUser, Registry.LocalMachine })
                {
                    try
                    {
                        using (RegistryKey chave = raiz.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\App Paths\" + nome))
                        {
                            string caminho = chave == null ? null : chave.GetValue("") as string;
                            if (!string.IsNullOrEmpty(caminho) && File.Exists(caminho.Trim('"'))) return caminho.Trim('"');
                        }
                    }
                    catch (Exception) { }
                }
            }
            foreach (string fixo in new[] {
                @"%ProgramFiles%\Google\Chrome\Application\chrome.exe", @"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                @"%LocalAppData%\Google\Chrome\Application\chrome.exe", @"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                @"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" })
            {
                string caminho = Environment.ExpandEnvironmentVariables(fixo);
                if (File.Exists(caminho)) return caminho;
            }
            return null;
        }

        static int Desinstalar()
        {
            string pergunta = "DESINSTALAR O GERENCIADOR DE UPLOADS NF?";
            if (Instalacao.AcessoRemotoInstalado()) pergunta += "\n\nO ACESSO REMOTO GALINTREMOTE CONTINUA INSTALADO.";
            if (MessageBox.Show(pergunta, Nome, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return 1;
            Instalacao.Apagar(AtalhoAreaDeTrabalho);
            Instalacao.Apagar(AtalhoMenuIniciar);
            try { Registry.CurrentUser.DeleteSubKeyTree(ChaveDesinstalar, false); } catch (Exception) { }
            try
            {
                // A pasta sai depois que este programa fechar (ele pode estar rodando de dentro dela).
                Process.Start(new ProcessStartInfo("cmd.exe", "/c ping 127.0.0.1 -n 3 > nul & rmdir /s /q \"" + Pasta + "\"")
                {
                    CreateNoWindow = true, UseShellExecute = false, WindowStyle = ProcessWindowStyle.Hidden, WorkingDirectory = Path.GetTempPath(),
                });
            }
            catch (Exception) { }
            MessageBox.Show("PRONTO. O GERENCIADOR DE UPLOADS NF FOI DESINSTALADO.", Nome, MessageBoxButtons.OK, MessageBoxIcon.Information);
            return 0;
        }
    }

    static class Instalacao
    {
        public const string ExeRemoto = "GalintRemote64-ALMOXARIFADO.exe";
        public const string MshRemoto = "GalintRemote64-ALMOXARIFADO.msh";

        public static void CopiarPrograma()
        {
            Directory.CreateDirectory(Programa.Pasta);
            if (!Programa.MesmoArquivo(Application.ExecutablePath, Programa.ExeInstalado))
                File.Copy(Application.ExecutablePath, Programa.ExeInstalado, true);
        }

        public static void CriarAtalhos()
        {
            CriarAtalho(Programa.AtalhoAreaDeTrabalho);
            Directory.CreateDirectory(Path.GetDirectoryName(Programa.AtalhoMenuIniciar));
            CriarAtalho(Programa.AtalhoMenuIniciar);
        }

        static void CriarAtalho(string arquivo)
        {
            Type tipo = Type.GetTypeFromProgID("WScript.Shell");
            object shell = Activator.CreateInstance(tipo);
            try
            {
                object atalho = tipo.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { arquivo });
                try
                {
                    Type t = atalho.GetType();
                    t.InvokeMember("TargetPath", BindingFlags.SetProperty, null, atalho, new object[] { Programa.ExeInstalado });
                    t.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, atalho, new object[] { Programa.Pasta });
                    t.InvokeMember("IconLocation", BindingFlags.SetProperty, null, atalho, new object[] { Programa.ExeInstalado + ",0" });
                    t.InvokeMember("Description", BindingFlags.SetProperty, null, atalho, new object[] { "ENVIAR AS NOTAS FISCAIS PARA O ALMOXARIFADO" });
                    t.InvokeMember("Save", BindingFlags.InvokeMethod, null, atalho, null);
                }
                finally { Marshal.FinalReleaseComObject(atalho); }
            }
            finally { Marshal.FinalReleaseComObject(shell); }
        }

        public static void RegistrarDesinstalacao()
        {
            using (RegistryKey chave = Registry.CurrentUser.CreateSubKey(Programa.ChaveDesinstalar))
            {
                chave.SetValue("DisplayName", Programa.Nome);
                chave.SetValue("DisplayVersion", Programa.Versao);
                chave.SetValue("Publisher", "GALINT");
                chave.SetValue("DisplayIcon", Programa.ExeInstalado + ",0");
                chave.SetValue("InstallLocation", Programa.Pasta);
                chave.SetValue("UninstallString", "\"" + Programa.ExeInstalado + "\" /desinstalar");
                chave.SetValue("NoModify", 1, RegistryValueKind.DWord);
                chave.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                chave.SetValue("EstimatedSize", (int)(new FileInfo(Programa.ExeInstalado).Length / 1024), RegistryValueKind.DWord);
            }
        }

        public static void Apagar(string arquivo)
        {
            try { if (File.Exists(arquivo)) File.Delete(arquivo); } catch (Exception) { }
        }

        public static bool TemAcessoRemoto()
        {
            return Assembly.GetExecutingAssembly().GetManifestResourceInfo(ExeRemoto) != null;
        }

        public static bool AcessoRemotoInstalado()
        {
            try
            {
                foreach (ServiceController servico in ServiceController.GetServices())
                {
                    using (servico)
                    {
                        string nome = (servico.ServiceName ?? "").ToLowerInvariant();
                        string exibido = (servico.DisplayName ?? "").ToLowerInvariant();
                        if (nome == "galintremote" || exibido.Contains("galintremote") || nome == "mesh agent") return true;
                    }
                }
            }
            catch (Exception) { }
            return false;
        }

        static void Extrair(string recurso, string destino)
        {
            using (Stream origem = Assembly.GetExecutingAssembly().GetManifestResourceStream(recurso))
            using (FileStream arquivo = File.Create(destino))
            {
                origem.CopyTo(arquivo);
            }
        }

        // null quando instalou; senão o motivo, para a tela.
        public static string InstalarAcessoRemoto()
        {
            string pasta = Path.Combine(Path.GetTempPath(), "GerenciadorUploadsNF");
            string exe = Path.Combine(pasta, ExeRemoto);
            try
            {
                Directory.CreateDirectory(pasta);
                Extrair(ExeRemoto, exe);
                if (Assembly.GetExecutingAssembly().GetManifestResourceInfo(MshRemoto) != null) Extrair(MshRemoto, Path.Combine(pasta, MshRemoto));
            }
            catch (Exception) { return "NÃO DEU PARA PREPARAR"; }
            Process processo;
            try
            {
                processo = Process.Start(new ProcessStartInfo(exe, "-fullinstall")
                {
                    Verb = "runas", UseShellExecute = true, WorkingDirectory = pasta, WindowStyle = ProcessWindowStyle.Hidden,
                });
            }
            catch (Win32Exception erro)
            {
                return erro.NativeErrorCode == 1223 ? "PERMISSÃO DO WINDOWS NEGADA" : "NÃO DEU PARA INSTALAR";
            }
            if (processo != null) processo.WaitForExit(180000);
            for (int i = 0; i < 40; i++)
            {
                if (AcessoRemotoInstalado()) return null;
                Thread.Sleep(500);
            }
            return "NÃO DEU PARA INSTALAR";
        }
    }

    // ---------------------------------------------------------------- aparência ----------------------------------------
    static class Cores
    {
        public static readonly Color Texto = Color.FromArgb(226, 232, 240);
        public static readonly Color Claro = Color.FromArgb(203, 213, 225);
        public static readonly Color Suave = Color.FromArgb(148, 163, 184);
        public static readonly Color Apagado = Color.FromArgb(100, 116, 139);
        public static readonly Color Ciano = Color.FromArgb(103, 232, 249);
        public static readonly Color Azul = Color.FromArgb(34, 176, 230);
        public static readonly Color AzulEscuro = Color.FromArgb(19, 134, 187);
        public static readonly Color Verde = Color.FromArgb(74, 222, 128);
        public static readonly Color Ambar = Color.FromArgb(251, 191, 36);
        public static readonly Color Vermelho = Color.FromArgb(248, 113, 113);
        public static readonly Color Fundo = Color.FromArgb(11, 22, 38);

        public static GraphicsPath Arredondado(RectangleF r, float raio)
        {
            var caminho = new GraphicsPath();
            float d = Math.Min(raio * 2, Math.Min(r.Width, r.Height));
            if (d <= 0) { caminho.AddRectangle(r); return caminho; }
            caminho.AddArc(r.X, r.Y, d, d, 180, 90);
            caminho.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            caminho.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            caminho.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            caminho.CloseFigure();
            return caminho;
        }

        public static void Texto_(Graphics g, string texto, Font fonte, Rectangle area, Color cor, TextFormatFlags extra)
        {
            TextRenderer.DrawText(g, texto, fonte, area, cor, TextFormatFlags.NoPrefix | TextFormatFlags.EndEllipsis | extra);
        }

        public static Image Logo()
        {
            using (Stream dados = Assembly.GetExecutingAssembly().GetManifestResourceStream("logo.png"))
            {
                return dados == null ? null : new Bitmap(dados);
            }
        }
    }

    class Base : Control
    {
        public Base()
        {
            SetStyle(ControlStyles.SupportsTransparentBackColor | ControlStyles.OptimizedDoubleBuffer | ControlStyles.AllPaintingInWmPaint
                     | ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            BackColor = Color.Transparent;
        }

        protected static float K(Graphics g) { return g.DpiX / 96f; }
    }

    class Botao : Base
    {
        readonly bool principal;
        bool sobre, apertado;

        public Botao(string texto, bool principal)
        {
            Text = texto;
            this.principal = principal;
            Cursor = Cursors.Hand;
            Font = new Font("Segoe UI", 9.75f, FontStyle.Bold);
        }

        protected override void OnMouseEnter(EventArgs e) { sobre = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { sobre = false; apertado = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnMouseDown(MouseEventArgs e) { apertado = true; Invalidate(); base.OnMouseDown(e); }
        protected override void OnMouseUp(MouseEventArgs e) { apertado = false; Invalidate(); base.OnMouseUp(e); }
        protected override void OnEnabledChanged(EventArgs e) { Invalidate(); base.OnEnabledChanged(e); }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            float k = K(g);
            var r = new RectangleF(1, 1, Width - 2.5f, Height - 2.5f);
            using (GraphicsPath caminho = Cores.Arredondado(r, 9 * k))
            {
                if (principal)
                {
                    Color cima = !Enabled ? Color.FromArgb(71, 85, 105) : sobre ? Color.FromArgb(94, 210, 250) : Cores.Azul;
                    Color baixo = !Enabled ? Color.FromArgb(51, 65, 85) : apertado ? Color.FromArgb(12, 96, 136) : Cores.AzulEscuro;
                    using (var sombra = new SolidBrush(Color.FromArgb(70, 2, 8, 23)))
                    using (GraphicsPath abaixo = Cores.Arredondado(new RectangleF(r.X, r.Y + 2 * k, r.Width, r.Height), 9 * k))
                        g.FillPath(sombra, abaixo);
                    using (var pincel = new LinearGradientBrush(r, cima, baixo, LinearGradientMode.Vertical)) g.FillPath(pincel, caminho);
                    using (var borda = new Pen(Color.FromArgb(Enabled ? 110 : 40, 255, 255, 255), 1)) g.DrawPath(borda, caminho);
                }
                else
                {
                    using (var fundo = new SolidBrush(Color.FromArgb(sobre ? 46 : 20, 148, 163, 184))) g.FillPath(fundo, caminho);
                    using (var borda = new Pen(Color.FromArgb(sobre ? 140 : 90, 148, 163, 184), 1)) g.DrawPath(borda, caminho);
                }
            }
            Cores.Texto_(g, Text, Font, new Rectangle(0, apertado ? 1 : 0, Width, Height), Enabled ? Color.White : Cores.Suave,
                         TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine);
        }
    }

    class BotaoJanela : Base
    {
        readonly bool fechar;
        bool sobre;

        public BotaoJanela(bool fechar) { this.fechar = fechar; Cursor = Cursors.Hand; }
        protected override void OnMouseEnter(EventArgs e) { sobre = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { sobre = false; Invalidate(); base.OnMouseLeave(e); }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            float k = K(g);
            if (sobre)
            {
                using (var fundo = new SolidBrush(fechar ? Color.FromArgb(200, 220, 38, 38) : Color.FromArgb(50, 148, 163, 184)))
                using (GraphicsPath caminho = Cores.Arredondado(new RectangleF(0, 0, Width - 1, Height - 1), 6 * k))
                    g.FillPath(fundo, caminho);
            }
            float c = Width / 2f, m = Height / 2f, t = 5 * k;
            using (var caneta = new Pen(sobre ? Color.White : Cores.Suave, 1.6f * k))
            {
                if (fechar) { g.DrawLine(caneta, c - t, m - t, c + t, m + t); g.DrawLine(caneta, c - t, m + t, c + t, m - t); }
                else g.DrawLine(caneta, c - t, m, c + t, m);
            }
        }
    }

    class Opcao : Base
    {
        public string Titulo, Detalhe, Situacao;
        public bool Marcada = true, Fixa;
        bool sobre;

        public Opcao(string titulo, string detalhe) { Titulo = titulo; Detalhe = detalhe; Cursor = Cursors.Hand; }
        protected override void OnMouseEnter(EventArgs e) { sobre = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { sobre = false; Invalidate(); base.OnMouseLeave(e); }

        protected override void OnClick(EventArgs e)
        {
            if (!Fixa) { Marcada = !Marcada; Invalidate(); }
            base.OnClick(e);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            float k = K(g);
            var r = new RectangleF(0.5f, 0.5f, Width - 1.5f, Height - 1.5f);
            bool destaque = Marcada && !Fixa;
            using (GraphicsPath caminho = Cores.Arredondado(r, 10 * k))
            {
                using (var fundo = new SolidBrush(Color.FromArgb(destaque ? 34 : (sobre && !Fixa ? 26 : 16), destaque ? 34 : 148, destaque ? 211 : 163, destaque ? 238 : 184)))
                    g.FillPath(fundo, caminho);
                using (var borda = new Pen(destaque ? Color.FromArgb(150, 103, 232, 249) : Color.FromArgb(60, 148, 163, 184), 1)) g.DrawPath(borda, caminho);
            }
            // a caixinha
            float lado = 22 * k, x = 16 * k, y = (Height - lado) / 2f;
            var caixa = new RectangleF(x, y, lado, lado);
            using (GraphicsPath quadro = Cores.Arredondado(caixa, 6 * k))
            {
                if (Marcada)
                {
                    Color cima = Fixa ? (Situacao != null ? Cores.Verde : Cores.Apagado) : Cores.Azul;
                    Color baixo = Fixa ? (Situacao != null ? Color.FromArgb(22, 163, 74) : Color.FromArgb(71, 85, 105)) : Cores.AzulEscuro;
                    using (var pincel = new LinearGradientBrush(caixa, cima, baixo, LinearGradientMode.Vertical)) g.FillPath(pincel, quadro);
                    using (var visto = new Pen(Color.White, 2.4f * k) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round })
                        g.DrawLines(visto, new[] { new PointF(x + 5.5f * k, y + 11.5f * k), new PointF(x + 9.5f * k, y + 15.5f * k), new PointF(x + 16.5f * k, y + 7f * k) });
                }
                else
                {
                    using (var borda = new Pen(Cores.Suave, 1.6f * k)) g.DrawPath(borda, quadro);
                }
            }
            int texto = (int)(52 * k);
            int direita = Situacao != null ? (int)(110 * k) : (int)(14 * k);
            using (var titulo = new Font("Segoe UI", 10f, FontStyle.Bold))
                Cores.Texto_(g, Titulo, titulo, new Rectangle(texto, (int)(11 * k), Width - texto - direita, (int)(22 * k)), Color.White, TextFormatFlags.Left);
            using (var detalhe = new Font("Segoe UI", 8.25f, FontStyle.Bold))
                Cores.Texto_(g, Detalhe, detalhe, new Rectangle(texto, (int)(34 * k), Width - texto - (int)(14 * k), (int)(20 * k)), Cores.Suave, TextFormatFlags.Left);
            if (Situacao != null)
            {
                using (var situacao = new Font("Segoe UI", 8.25f, FontStyle.Bold))
                    Cores.Texto_(g, Situacao, situacao, new Rectangle(Width - (int)(120 * k), (int)(11 * k), (int)(106 * k), (int)(22 * k)), Cores.Verde, TextFormatFlags.Right);
            }
        }
    }

    // A barra em blocos do modal de envio do site (nf-upload.js): trilho escuro, enchimento azul em blocos, listras
    // andando enquanto trabalha e o fio verde em cima.
    class BarraEmBlocos : Base
    {
        float valor;
        int passo;
        public bool Andando;
        readonly System.Windows.Forms.Timer relogio = new System.Windows.Forms.Timer { Interval = 45 };

        public BarraEmBlocos()
        {
            relogio.Tick += delegate { if (Andando) { passo = (passo + 1) % 17; Invalidate(); } };
            relogio.Start();
        }

        public float Valor
        {
            get { return valor; }
            set { valor = Math.Max(0, Math.Min(1, value)); Invalidate(); }
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) relogio.Dispose();
            base.Dispose(disposing);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            float k = K(g);
            var r = new RectangleF(0.5f, 0.5f, Width - 1.5f, Height - 1.5f);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (GraphicsPath trilho = Cores.Arredondado(r, 4 * k))
            {
                using (var fundo = new SolidBrush(Color.FromArgb(43, 48, 57))) g.FillPath(fundo, trilho);
                g.SetClip(trilho);
                g.SmoothingMode = SmoothingMode.None;
                float cheio = (Width - 2) * valor;
                if (cheio > 0.5f)
                {
                    var area = new RectangleF(1, 1, cheio, Height - 2);
                    using (var pincel = new LinearGradientBrush(new RectangleF(0, 0, Width, Height), Color.White, Color.Black, LinearGradientMode.Vertical))
                    {
                        pincel.InterpolationColors = new ColorBlend
                        {
                            Colors = new[] { Color.FromArgb(127, 224, 255), Cores.Azul, Cores.AzulEscuro },
                            Positions = new[] { 0f, 0.45f, 1f },
                        };
                        g.FillRectangle(pincel, area);
                    }
                    if (Andando)
                    {
                        g.SetClip(area, CombineMode.Intersect);
                        g.SmoothingMode = SmoothingMode.AntiAlias;
                        float periodo = 17 * k, largura = 6 * k;
                        using (var listra = new SolidBrush(Color.FromArgb(60, 255, 255, 255)))
                        {
                            for (float x = -Height - periodo + passo * k; x < cheio + Height; x += periodo)
                                g.FillPolygon(listra, new[] { new PointF(x, Height), new PointF(x + largura, Height), new PointF(x + largura + Height, 0), new PointF(x + Height, 0) });
                        }
                        g.SmoothingMode = SmoothingMode.None;
                        g.SetClip(trilho);
                    }
                    using (var fio = new LinearGradientBrush(new RectangleF(0, 0, Math.Max(1, cheio), 3 * k), Color.FromArgb(21, 128, 61), Cores.Verde, LinearGradientMode.Horizontal))
                        g.FillRectangle(fio, 1, 1, cheio, 3 * k);
                }
                using (var separador = new Pen(Color.FromArgb(80, 0, 0, 0), 1))
                {
                    for (float x = 12 * k; x < Width - 1; x += 12 * k) g.DrawLine(separador, x, 1, x, Height - 2);
                }
                g.ResetClip();
                g.SmoothingMode = SmoothingMode.AntiAlias;
                using (var borda = new Pen(Color.FromArgb(4, 7, 12), 1)) g.DrawPath(borda, trilho);
            }
        }
    }

    enum EstadoEtapa { Esperando, Fazendo, Feita, Erro }

    class Etapa : Base
    {
        EstadoEtapa estado;
        string detalhe;
        int giro;
        readonly System.Windows.Forms.Timer relogio = new System.Windows.Forms.Timer { Interval = 40 };

        public Etapa(string texto)
        {
            Text = texto;
            relogio.Tick += delegate { if (estado == EstadoEtapa.Fazendo) { giro = (giro + 12) % 360; Invalidate(); } };
            relogio.Start();
        }

        public EstadoEtapa Estado { get { return estado; } set { estado = value; Invalidate(); } }
        public string Detalhe { get { return detalhe; } set { detalhe = value; Invalidate(); } }

        protected override void Dispose(bool disposing)
        {
            if (disposing) relogio.Dispose();
            base.Dispose(disposing);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            float k = K(g);
            float lado = 18 * k, y = (Height - lado) / 2f;
            var circulo = new RectangleF(1 * k, y, lado, lado);
            switch (estado)
            {
                case EstadoEtapa.Esperando:
                    using (var anel = new Pen(Cores.Apagado, 1.6f * k)) g.DrawEllipse(anel, circulo);
                    break;
                case EstadoEtapa.Fazendo:
                    using (var anel = new Pen(Color.FromArgb(60, 103, 232, 249), 2.2f * k)) g.DrawEllipse(anel, circulo);
                    using (var arco = new Pen(Cores.Ciano, 2.2f * k) { StartCap = LineCap.Round, EndCap = LineCap.Round }) g.DrawArc(arco, circulo, giro, 100);
                    break;
                case EstadoEtapa.Feita:
                    using (var fundo = new SolidBrush(Color.FromArgb(22, 163, 74))) g.FillEllipse(fundo, circulo);
                    using (var visto = new Pen(Color.White, 2f * k) { StartCap = LineCap.Round, EndCap = LineCap.Round })
                        g.DrawLines(visto, new[] { new PointF(circulo.X + 5 * k, y + 9.5f * k), new PointF(circulo.X + 8 * k, y + 12.5f * k), new PointF(circulo.X + 13.5f * k, y + 6 * k) });
                    break;
                default:
                    using (var fundo = new SolidBrush(Color.FromArgb(220, 38, 38))) g.FillEllipse(fundo, circulo);
                    using (var xis = new Pen(Color.White, 2f * k) { StartCap = LineCap.Round, EndCap = LineCap.Round })
                    {
                        float c = circulo.X + lado / 2, m = y + lado / 2, t = 3.6f * k;
                        g.DrawLine(xis, c - t, m - t, c + t, m + t);
                        g.DrawLine(xis, c - t, m + t, c + t, m - t);
                    }
                    break;
            }
            Color cor = estado == EstadoEtapa.Esperando ? Cores.Apagado : estado == EstadoEtapa.Erro ? Cores.Vermelho : estado == EstadoEtapa.Fazendo ? Color.White : Cores.Claro;
            int x = (int)(30 * k);
            using (var fonte = new Font("Segoe UI", 9.75f, estado == EstadoEtapa.Fazendo ? FontStyle.Bold : FontStyle.Regular))
                Cores.Texto_(g, Text, fonte, new Rectangle(x, 0, Width - x - (int)(200 * k), Height), cor, TextFormatFlags.Left | TextFormatFlags.VerticalCenter);
            if (!string.IsNullOrEmpty(detalhe))
            {
                using (var fonte = new Font("Segoe UI", 8.25f, FontStyle.Bold))
                    Cores.Texto_(g, detalhe, fonte, new Rectangle(Width - (int)(200 * k), 0, (int)(198 * k), Height),
                                 estado == EstadoEtapa.Erro ? Cores.Vermelho : Cores.Verde, TextFormatFlags.Right | TextFormatFlags.VerticalCenter);
            }
        }
    }

    class Selo : Base
    {
        public bool Certo = true;

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            float k = K(g);
            var r = new RectangleF(6 * k, 6 * k, Width - 12 * k, Height - 12 * k);
            Color cor = Certo ? Cores.Verde : Cores.Vermelho;
            for (int i = 3; i >= 1; i--)
            {
                using (var brilho = new SolidBrush(Color.FromArgb(18, cor)))
                    g.FillEllipse(brilho, RectangleF.Inflate(r, i * 2 * k, i * 2 * k));
            }
            using (var pincel = new LinearGradientBrush(r, Certo ? Color.FromArgb(110, 240, 160) : Color.FromArgb(252, 165, 165),
                                                        Certo ? Color.FromArgb(22, 163, 74) : Color.FromArgb(185, 28, 28), LinearGradientMode.Vertical))
                g.FillEllipse(pincel, r);
            using (var caneta = new Pen(Color.White, 6 * k) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round })
            {
                float cx = r.X + r.Width / 2, cy = r.Y + r.Height / 2, t = r.Width * 0.2f;
                if (Certo)
                    g.DrawLines(caneta, new[] { new PointF(cx - t * 1.15f, cy + t * 0.05f), new PointF(cx - t * 0.3f, cy + t * 0.9f), new PointF(cx + t * 1.25f, cy - t * 0.8f) });
                else
                {
                    g.DrawLine(caneta, cx - t, cy - t, cx + t, cy + t);
                    g.DrawLine(caneta, cx - t, cy + t, cx + t, cy - t);
                }
            }
        }
    }

    // ---------------------------------------------------------------- janelas -------------------------------------------
    class JanelaBase : Form
    {
        [DllImport("user32.dll")] static extern bool ReleaseCapture();
        [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr janela, int mensagem, IntPtr w, IntPtr l);
        [DllImport("gdi32.dll")] static extern IntPtr CreateRoundRectRgn(int x1, int y1, int x2, int y2, int w, int h);
        [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr objeto);

        protected JanelaBase(int largura, int altura)
        {
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            ClientSize = new Size(largura, altura);
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.CenterScreen;
            Text = Programa.Nome;
            Font = new Font("Segoe UI", 9.75f);
            ForeColor = Cores.Texto;
            BackColor = Cores.Fundo;
            DoubleBuffered = true;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams parametros = base.CreateParams;
                parametros.ExStyle |= 0x02000000;      // WS_EX_COMPOSITED: sem piscar
                parametros.ClassStyle |= 0x00020000;   // CS_DROPSHADOW
                return parametros;
            }
        }

        protected float Escala { get { using (Graphics g = CreateGraphics()) return g.DpiX / 96f; } }

        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            int raio = (int)(28 * Escala);
            IntPtr regiao = CreateRoundRectRgn(0, 0, Width + 1, Height + 1, raio, raio);
            Region = Region.FromHrgn(regiao);
            DeleteObject(regiao);
        }

        protected void Arrastavel(Control controle)
        {
            controle.MouseDown += (s, e) =>
            {
                if (e.Button != MouseButtons.Left) return;
                ReleaseCapture();
                SendMessage(Handle, 0xA1, (IntPtr)2, IntPtr.Zero);
            };
        }

        protected override void OnPaintBackground(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            Rectangle r = ClientRectangle;
            using (var pincel = new LinearGradientBrush(r, Color.White, Color.Black, LinearGradientMode.Vertical))
            {
                pincel.InterpolationColors = new ColorBlend
                {
                    Colors = new[] { Color.FromArgb(21, 56, 90), Color.FromArgb(13, 31, 53), Color.FromArgb(10, 20, 36) },
                    Positions = new[] { 0f, 0.42f, 1f },
                };
                g.FillRectangle(pincel, r);
            }
            using (var luz = new GraphicsPath())
            {
                luz.AddEllipse(-r.Width * 0.35f, -r.Height * 0.75f, r.Width * 1.0f, r.Height * 1.15f);
                using (var brilho = new PathGradientBrush(luz) { CenterColor = Color.FromArgb(46, 34, 211, 238), SurroundColors = new[] { Color.FromArgb(0, 34, 211, 238) } })
                    g.FillPath(brilho, luz);
            }
            PintarFundo(g, Escala);
            using (GraphicsPath borda = Cores.Arredondado(new RectangleF(0.5f, 0.5f, r.Width - 1.5f, r.Height - 1.5f), 14 * Escala))
            using (var caneta = new Pen(Color.FromArgb(120, 103, 232, 249), 1))
                g.DrawPath(caneta, borda);
        }

        protected virtual void PintarFundo(Graphics g, float k) { }

        protected Label Rotulo(string texto, int x, int y, int largura, int altura, float tamanho, FontStyle estilo, Color cor, ContentAlignment alinhamento)
        {
            var rotulo = new Label
            {
                Text = texto, Location = new Point(x, y), Size = new Size(largura, altura), AutoSize = false, BackColor = Color.Transparent,
                ForeColor = cor, Font = new Font("Segoe UI", tamanho, estilo), TextAlign = alinhamento, UseMnemonic = false, AutoEllipsis = true,
            };
            Controls.Add(rotulo);
            return rotulo;
        }
    }

    class JanelaInstalador : JanelaBase
    {
        readonly List<Control> inicio = new List<Control>(), instalando = new List<Control>(), pronto = new List<Control>();
        readonly Opcao opGerenciador, opRemoto;
        readonly Botao btInstalar, btCancelar, btAbrir, btFechar;
        readonly BarraEmBlocos barra;
        readonly Label lbFazendo, lbPct, lbNota, lbProntoTitulo, lbProntoTexto, lbProntoAviso;
        readonly Etapa etCopiar, etAtalhos, etRemoto;
        readonly Selo selo;
        readonly System.Windows.Forms.Timer anima = new System.Windows.Forms.Timer { Interval = 30 };
        readonly bool remotoJaInstalado;
        System.Windows.Forms.Timer autoInicio, autoFim;
        volatile float alvo;
        float atual;
        volatile bool devagar, trabalhando;

        public JanelaInstalador() : base(620, 440)
        {
            SuspendLayout();
            var logo = new PictureBox { Location = new Point(30, 28), Size = new Size(68, 68), SizeMode = PictureBoxSizeMode.Zoom, BackColor = Color.Transparent, Image = Cores.Logo() };
            Controls.Add(logo);
            Label titulo = Rotulo("GERENCIADOR DE UPLOADS NF", 110, 34, 420, 34, 16f, FontStyle.Bold, Color.White, ContentAlignment.MiddleLeft);
            Label subtitulo = Rotulo("GALINT  ·  ALMOXARIFADO  ·  VERSÃO " + Programa.Versao, 112, 68, 420, 22, 8.25f, FontStyle.Bold, Cores.Ciano, ContentAlignment.MiddleLeft);
            var minimizar = new BotaoJanela(false) { Location = new Point(546, 12), Size = new Size(30, 28) };
            var fechar = new BotaoJanela(true) { Location = new Point(578, 12), Size = new Size(30, 28) };
            minimizar.Click += delegate { WindowState = FormWindowState.Minimized; };
            fechar.Click += delegate { Close(); };
            Controls.Add(minimizar);
            Controls.Add(fechar);
            Arrastavel(this); Arrastavel(logo); Arrastavel(titulo); Arrastavel(subtitulo);

            // 1) escolher
            inicio.Add(Rotulo("ENVIE AS NOTAS FISCAIS PARA O ALMOXARIFADO COM UM CLIQUE.", 32, 132, 556, 24, 10f, FontStyle.Bold, Cores.Claro, ContentAlignment.MiddleLeft));
            opGerenciador = new Opcao("GERENCIADOR DE UPLOADS NF", "ATALHO NA ÁREA DE TRABALHO E NO MENU INICIAR  ·  NA REDE E PELA INTERNET")
            {
                Location = new Point(32, 168), Size = new Size(556, 64), Fixa = true, Cursor = Cursors.Default,
            };
            // O GalintRemote entra junto, automático (o usuário pediu, 09/12/2026): item fixo, sem caixinha de escolher.
            opRemoto = new Opcao("ACESSO REMOTO GALINTREMOTE", "SUPORTE DO ALMOXARIFADO NESTE COMPUTADOR  ·  PEDE A PERMISSÃO DO WINDOWS")
            {
                Location = new Point(32, 242), Size = new Size(556, 64), Fixa = true, Cursor = Cursors.Default,
            };
            remotoJaInstalado = Instalacao.AcessoRemotoInstalado();
            if (remotoJaInstalado) opRemoto.Situacao = "JÁ INSTALADO";
            Controls.Add(opGerenciador);
            Controls.Add(opRemoto);
            inicio.Add(opGerenciador);
            if (Instalacao.TemAcessoRemoto()) inicio.Add(opRemoto); else opRemoto.Visible = false;
            inicio.Add(Rotulo("A INSTALAÇÃO COMEÇA SOZINHA.\nSE PRECISAR, É SÓ CANCELAR.", 32, 376, 296, 44, 8.25f, FontStyle.Bold, Cores.Suave, ContentAlignment.MiddleLeft));
            btCancelar = new Botao("CANCELAR", false) { Location = new Point(336, 378), Size = new Size(120, 42) };
            btInstalar = new Botao("INSTALAR", true) { Location = new Point(468, 378), Size = new Size(120, 42) };
            btCancelar.Click += delegate { if (autoInicio != null) autoInicio.Stop(); Close(); };
            btInstalar.Click += delegate { Instalar(); };
            Controls.Add(btCancelar);
            Controls.Add(btInstalar);
            inicio.Add(btCancelar);
            inicio.Add(btInstalar);

            // 2) instalando
            lbFazendo = Rotulo("INSTALANDO…", 32, 136, 440, 30, 13f, FontStyle.Bold, Color.White, ContentAlignment.MiddleLeft);
            lbPct = Rotulo("0%", 488, 136, 100, 30, 15f, FontStyle.Bold, Cores.Verde, ContentAlignment.MiddleRight);
            barra = new BarraEmBlocos { Location = new Point(32, 174), Size = new Size(556, 22) };
            Controls.Add(barra);
            etCopiar = new Etapa("COPIANDO O GERENCIADOR") { Location = new Point(34, 214), Size = new Size(554, 30) };
            etAtalhos = new Etapa("CRIANDO OS ATALHOS") { Location = new Point(34, 246), Size = new Size(554, 30) };
            etRemoto = new Etapa("INSTALANDO O ACESSO REMOTO GALINTREMOTE") { Location = new Point(34, 278), Size = new Size(554, 30) };
            Controls.Add(etCopiar);
            Controls.Add(etAtalhos);
            Controls.Add(etRemoto);
            lbNota = Rotulo("SE O WINDOWS PERGUNTAR, CLIQUE EM SIM.", 32, 322, 556, 24, 9.75f, FontStyle.Bold, Cores.Ambar, ContentAlignment.MiddleLeft);
            instalando.AddRange(new Control[] { lbFazendo, lbPct, barra, etCopiar, etAtalhos, etRemoto });

            // 3) pronto
            selo = new Selo { Location = new Point(266, 124), Size = new Size(88, 88) };
            Controls.Add(selo);
            lbProntoTitulo = Rotulo("TUDO PRONTO!", 32, 220, 556, 40, 20f, FontStyle.Bold, Cores.Verde, ContentAlignment.MiddleCenter);
            lbProntoTexto = Rotulo("O GERENCIADOR DE UPLOADS NF ESTÁ NA ÁREA DE TRABALHO.", 32, 262, 556, 26, 10f, FontStyle.Bold, Cores.Claro, ContentAlignment.MiddleCenter);
            lbProntoAviso = Rotulo("", 32, 292, 556, 44, 9f, FontStyle.Bold, Cores.Ambar, ContentAlignment.TopCenter);
            btFechar = new Botao("FECHAR", false) { Location = new Point(336, 378), Size = new Size(120, 42) };
            btAbrir = new Botao("ABRIR AGORA", true) { Location = new Point(468, 378), Size = new Size(120, 42) };
            btFechar.Click += delegate { if (autoFim != null) autoFim.Stop(); Close(); };
            btAbrir.Click += delegate { AbrirEFechar(); };
            Controls.Add(btFechar);
            Controls.Add(btAbrir);
            pronto.AddRange(new Control[] { selo, lbProntoTitulo, lbProntoTexto, lbProntoAviso, btFechar, btAbrir });

            anima.Tick += delegate { Animar(); };
            Mostrar(inicio);
            ResumeLayout(false);
            AcceptButton = null;
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            btInstalar.Focus();
            // Menos cliques (pedido do usuário): a instalação começa sozinha; o CANCELAR segura, se a pessoa quiser.
            autoInicio = new System.Windows.Forms.Timer { Interval = 1700 };
            autoInicio.Tick += delegate { autoInicio.Stop(); Instalar(); };
            autoInicio.Start();
        }

        void AbrirEFechar()
        {
            if (autoFim != null) autoFim.Stop();
            try { Process.Start(new ProcessStartInfo(Programa.ExeInstalado, "/abrir") { UseShellExecute = false }); } catch (Exception) { }
            Close();
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (e.KeyCode == Keys.Enter && btInstalar.Visible) Instalar();
            if (e.KeyCode == Keys.Escape && !trabalhando) Close();
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (trabalhando && e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; return; }
            base.OnFormClosing(e);
        }

        protected override void PintarFundo(Graphics g, float k)
        {
            using (var linha = new Pen(Color.FromArgb(46, 148, 163, 184), 1))
                g.DrawLine(linha, 32 * k, 114 * k, ClientSize.Width - 32 * k, 114 * k);
        }

        void Mostrar(List<Control> passo)
        {
            SuspendLayout();
            foreach (List<Control> grupo in new[] { inicio, instalando, pronto })
                foreach (Control controle in grupo) controle.Visible = grupo == passo;
            if (passo != instalando) lbNota.Visible = false;
            if (!Instalacao.TemAcessoRemoto()) opRemoto.Visible = false;
            ResumeLayout(true);
        }

        void Ui(Action acao)
        {
            if (IsDisposed || !IsHandleCreated) return;
            try { BeginInvoke(acao); } catch (InvalidOperationException) { }
        }

        void Animar()
        {
            atual += (alvo - atual) * (devagar ? 0.012f : 0.14f);
            if (Math.Abs(alvo - atual) < 0.002f) atual = alvo;
            barra.Valor = atual;
            barra.Andando = atual < 0.999f;
            lbPct.Text = (int)Math.Floor(atual * 100) + "%";
        }

        void Instalar()
        {
            if (trabalhando || !btInstalar.Visible) return;
            if (autoInicio != null) autoInicio.Stop();
            bool comRemoto = opRemoto.Visible && opRemoto.Marcada && !remotoJaInstalado;
            trabalhando = true;
            Mostrar(instalando);
            if (remotoJaInstalado) { etRemoto.Estado = EstadoEtapa.Feita; etRemoto.Detalhe = "JÁ INSTALADO"; }
            else etRemoto.Visible = comRemoto;
            anima.Start();
            var trabalho = new Thread(() => Trabalhar(comRemoto)) { IsBackground = true };
            trabalho.Start();
        }

        void Trabalhar(bool comRemoto)
        {
            string falha = null, avisoRemoto = null;
            float fatia = comRemoto ? 0.42f : 1f;
            Etapa emCurso = etCopiar;
            try
            {
                Ui(() => { etCopiar.Estado = EstadoEtapa.Fazendo; lbFazendo.Text = "COPIANDO O GERENCIADOR…"; alvo = fatia * 0.5f; });
                Instalacao.CopiarPrograma();
                Thread.Sleep(650);
                emCurso = etAtalhos;
                Ui(() => { etCopiar.Estado = EstadoEtapa.Feita; etAtalhos.Estado = EstadoEtapa.Fazendo; lbFazendo.Text = "CRIANDO OS ATALHOS…"; alvo = fatia * 0.85f; });
                Instalacao.CriarAtalhos();
                Instalacao.RegistrarDesinstalacao();
                Thread.Sleep(650);
                Ui(() => { etAtalhos.Estado = EstadoEtapa.Feita; alvo = fatia; });
            }
            catch (Exception erro)
            {
                falha = erro.Message;
                Etapa etapa = emCurso;
                Ui(() => { etapa.Estado = EstadoEtapa.Erro; etapa.Detalhe = "NÃO DEU"; });
            }
            if (falha == null && comRemoto)
            {
                Thread.Sleep(400);
                Ui(() =>
                {
                    etRemoto.Estado = EstadoEtapa.Fazendo;
                    lbFazendo.Text = "INSTALANDO O ACESSO REMOTO…";
                    lbNota.Visible = true;
                    devagar = true;
                    alvo = 0.94f;
                });
                avisoRemoto = Instalacao.InstalarAcessoRemoto();
                string aviso = avisoRemoto;
                Ui(() =>
                {
                    etRemoto.Estado = aviso == null ? EstadoEtapa.Feita : EstadoEtapa.Erro;
                    etRemoto.Detalhe = aviso;
                    lbNota.Visible = false;
                    devagar = false;
                });
            }
            if (falha == null) Ui(() => { alvo = 1f; });
            Thread.Sleep(900);
            string motivo = falha, remoto = avisoRemoto;
            Ui(() => Terminar(motivo, remoto));
        }

        void Terminar(string falha, string avisoRemoto)
        {
            trabalhando = false;
            anima.Stop();
            selo.Certo = falha == null;
            if (falha == null)
            {
                lbProntoTitulo.Text = "TUDO PRONTO!";
                lbProntoTitulo.ForeColor = Cores.Verde;
                lbProntoTexto.Text = "O GERENCIADOR DE UPLOADS NF ESTÁ NA ÁREA DE TRABALHO.";
                lbProntoAviso.Text = avisoRemoto == null ? "" : "ACESSO REMOTO NÃO INSTALADO: " + avisoRemoto + ".\nDÁ PARA INSTALAR DEPOIS, ABRINDO ESTE INSTALADOR DE NOVO.";
            }
            else
            {
                lbProntoTitulo.Text = "NÃO DEU PARA INSTALAR";
                lbProntoTitulo.ForeColor = Cores.Vermelho;
                lbProntoTexto.Text = falha.ToUpperInvariant();
                lbProntoAviso.Text = "";
            }
            Mostrar(pronto);
            btAbrir.Visible = falha == null;
            if (falha == null)
            {
                btAbrir.Focus();
                // Abre o Upload NF sozinho e fecha (menos cliques); o FECHAR/ABRIR AGORA fica para quem quiser adiantar.
                autoFim = new System.Windows.Forms.Timer { Interval = 3500 };
                autoFim.Tick += delegate { AbrirEFechar(); };
                autoFim.Start();
            }
            else btFechar.Focus();
        }

        // Desenha a janela num PNG, sem mostrar na tela (conferência da cara no construir.ps1).
        public static int Previa(string arquivo, string passo)
        {
            using (var janela = new JanelaInstalador())
            {
                janela.StartPosition = FormStartPosition.Manual;
                janela.Location = new Point(-6000, -6000);
                janela.ShowInTaskbar = false;
                janela.Show();
                if (passo == "instalando")
                {
                    janela.trabalhando = false;
                    janela.Mostrar(janela.instalando);
                    janela.etCopiar.Estado = EstadoEtapa.Feita;
                    janela.etAtalhos.Estado = EstadoEtapa.Feita;
                    janela.etRemoto.Visible = true;
                    janela.etRemoto.Estado = EstadoEtapa.Fazendo;
                    janela.lbFazendo.Text = "INSTALANDO O ACESSO REMOTO…";
                    janela.lbNota.Visible = true;
                    janela.barra.Valor = 0.62f;
                    janela.barra.Andando = true;
                    janela.lbPct.Text = "62%";
                }
                else if (passo == "pronto")
                {
                    janela.Terminar(null, "PERMISSÃO DO WINDOWS NEGADA");
                }
                Application.DoEvents();
                using (var imagem = new Bitmap(janela.Width, janela.Height))
                {
                    janela.DrawToBitmap(imagem, new Rectangle(0, 0, janela.Width, janela.Height));
                    imagem.Save(arquivo, System.Drawing.Imaging.ImageFormat.Png);
                }
                janela.Close();
            }
            return 0;
        }
    }

    // O atalho: uma janelinha "ABRINDO…" enquanto procura o GALINT na rede (até 1,5 s), depois o Upload NF no navegador.
    class JanelaAbrindo : JanelaBase
    {
        readonly Label texto;

        public JanelaAbrindo() : base(360, 120)
        {
            ShowInTaskbar = true;
            var logo = new PictureBox { Location = new Point(22, 26), Size = new Size(68, 68), SizeMode = PictureBoxSizeMode.Zoom, BackColor = Color.Transparent, Image = Cores.Logo() };
            Controls.Add(logo);
            Rotulo("GERENCIADOR DE UPLOADS NF", 102, 30, 240, 26, 10.5f, FontStyle.Bold, Color.White, ContentAlignment.MiddleLeft);
            texto = Rotulo("ABRINDO O GALINT…", 102, 58, 240, 24, 9f, FontStyle.Bold, Cores.Ciano, ContentAlignment.MiddleLeft);
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            var trabalho = new Thread(() =>
            {
                string endereco = Programa.Endereco();
                BeginInvoke((Action)(() =>
                {
                    texto.Text = endereco.StartsWith(Programa.Rede) ? "ABRINDO PELA REDE…" : "ABRINDO PELA INTERNET…";
                    try { Programa.AbrirNoNavegador(endereco); }
                    catch (Exception) { MessageBox.Show("NÃO DEU PARA ABRIR O NAVEGADOR.", Programa.Nome, MessageBoxButtons.OK, MessageBoxIcon.Warning); }
                    var fechar = new System.Windows.Forms.Timer { Interval = 1200 };
                    fechar.Tick += delegate { fechar.Stop(); Close(); };
                    fechar.Start();
                }));
            }) { IsBackground = true };
            trabalho.Start();
        }
    }
}
