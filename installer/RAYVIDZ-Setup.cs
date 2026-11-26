using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Windows.Forms;

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new SetupForm());
    }
}

internal sealed class SetupForm : Form
{
    private readonly string sourceRoot;
    private readonly TextBox installPath = new TextBox();
    private readonly CheckBox remoteAccess = new CheckBox();
    private readonly CheckBox installNarration = new CheckBox();
    private readonly TextBox log = new TextBox();
    private readonly Label gpuStatus = new Label();
    private readonly Button installButton = new Button();
    private readonly Button startButton = new Button();
    private readonly Button tokensButton = new Button();
    private readonly ProgressBar progress = new ProgressBar();
    private Process installProcess;

    public SetupForm()
    {
        sourceRoot = Directory.GetParent(AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar)).FullName;
        Text = "RAYVIDZ Setup";
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new Size(780, 650);
        Size = new Size(850, 700);
        BackColor = Color.FromArgb(17, 21, 27);
        ForeColor = Color.FromArgb(236, 239, 235);
        Font = new Font("Segoe UI", 9F);

        var header = new Panel { Dock = DockStyle.Top, Height = 96, BackColor = Color.FromArgb(27, 34, 29) };
        var title = new Label { Text = "RAYVIDZ", Font = new Font("Segoe UI", 22F, FontStyle.Bold), ForeColor = Color.FromArgb(196, 243, 97), AutoSize = true, Location = new Point(24, 14) };
        var subtitle = new Label { Text = "Set up the studio and local render worker on this PC", Font = new Font("Segoe UI", 10F), ForeColor = Color.FromArgb(220, 226, 215), AutoSize = true, Location = new Point(27, 58) };
        header.Controls.Add(title);
        header.Controls.Add(subtitle);
        Controls.Add(header);

        var content = new Panel { Dock = DockStyle.Fill, Padding = new Padding(24), BackColor = BackColor };
        Controls.Add(content);

        var pathLabel = new Label { Text = "Install folder", AutoSize = true, Location = new Point(24, 20) };
        content.Controls.Add(pathLabel);
        installPath.Text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "RAYVIDZ");
        installPath.Location = new Point(24, 45);
        installPath.Width = 630;
        content.Controls.Add(installPath);
        var browse = new Button { Text = "Browse…", Location = new Point(666, 43), Size = new Size(105, 30) };
        browse.Click += (s, e) => Browse();
        content.Controls.Add(browse);

        var machinePanel = new Panel { Location = new Point(24, 90), Size = new Size(747, 70), BackColor = Color.FromArgb(25, 31, 37), Padding = new Padding(12) };
        var machineTitle = new Label { Text = "PC readiness", Font = new Font("Segoe UI", 10F, FontStyle.Bold), AutoSize = true, Location = new Point(12, 8) };
        gpuStatus.Text = DetectGpu();
        gpuStatus.Location = new Point(12, 34);
        gpuStatus.Size = new Size(715, 24);
        gpuStatus.ForeColor = gpuStatus.Text.IndexOf("NVIDIA", StringComparison.OrdinalIgnoreCase) >= 0 ? Color.FromArgb(196, 243, 97) : Color.FromArgb(247, 196, 116);
        machinePanel.Controls.Add(machineTitle);
        machinePanel.Controls.Add(gpuStatus);
        content.Controls.Add(machinePanel);

        remoteAccess.Text = "Prepare protected LAN / tunnel access (generate browser and agent tokens)";
        remoteAccess.Checked = true;
        remoteAccess.AutoSize = true;
        remoteAccess.Location = new Point(24, 176);
        content.Controls.Add(remoteAccess);
        var networkNote = new Label {
            Text = "This keeps RAYVIDZ behind sign-in. Setup does not publish a public URL or change router/firewall rules. An authenticated tunnel such as Cloudflare Tunnel with an Access policy is configured separately.",
            Location = new Point(45, 201), Size = new Size(720, 48), ForeColor = Color.FromArgb(165, 177, 185)
        };
        content.Controls.Add(networkNote);

        installNarration.Text = "Install local Kokoro narration + English voice model (~350 MB)";
        installNarration.Checked = true;
        installNarration.AutoSize = true;
        installNarration.Location = new Point(24, 258);
        content.Controls.Add(installNarration);
        var logLabel = new Label { Text = "Setup progress", AutoSize = true, Location = new Point(24, 286), Font = new Font("Segoe UI", 10F, FontStyle.Bold) };
        content.Controls.Add(logLabel);
        log.Multiline = true;
        log.ReadOnly = true;
        log.ScrollBars = ScrollBars.Vertical;
        log.BackColor = Color.FromArgb(11, 14, 18);
        log.ForeColor = Color.FromArgb(222, 229, 224);
        log.BorderStyle = BorderStyle.FixedSingle;
        log.Location = new Point(24, 312);
        log.Size = new Size(747, 221);
        log.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
        content.Controls.Add(log);

        progress.Location = new Point(24, 545);
        progress.Size = new Size(747, 12);
        progress.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
        progress.Style = ProgressBarStyle.Marquee;
        progress.Visible = false;
        content.Controls.Add(progress);

        installButton.Text = "Install RAYVIDZ";
        installButton.Location = new Point(24, 572);
        installButton.Size = new Size(160, 38);
        installButton.BackColor = Color.FromArgb(196, 243, 97);
        installButton.ForeColor = Color.FromArgb(17, 21, 27);
        installButton.FlatStyle = FlatStyle.Flat;
        installButton.Font = new Font("Segoe UI", 9F, FontStyle.Bold);
        installButton.Click += (s, e) => Install();
        content.Controls.Add(installButton);

        startButton.Text = "Start RAYVIDZ";
        startButton.Location = new Point(198, 572);
        startButton.Size = new Size(140, 38);
        startButton.Enabled = false;
        startButton.Click += (s, e) => StartRayVidz();
        content.Controls.Add(startButton);

        tokensButton.Text = "Show access tokens";
        tokensButton.Location = new Point(350, 572);
        tokensButton.Size = new Size(160, 38);
        tokensButton.Enabled = false;
        tokensButton.Click += (s, e) => ShowTokens();
        content.Controls.Add(tokensButton);

        var guide = new Button { Text = "Remote access guide", Location = new Point(522, 572), Size = new Size(160, 38) };
        guide.Click += (s, e) => OpenRemoteGuide();
        content.Controls.Add(guide);

        var footer = new Label { Text = "Blender uses the GPU selected by the local Blender/driver configuration. NVIDIA drivers are detected, not silently replaced.", AutoSize = false, Size = new Size(747, 22), Location = new Point(24, 620), ForeColor = Color.FromArgb(150, 161, 168), Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right };
        content.Controls.Add(footer);

        log.AppendText("Package source: " + sourceRoot + Environment.NewLine);
        log.AppendText("Setup installs Python, Node.js, FFmpeg, Blender, backend packages, and the built interface." + Environment.NewLine);
    }

    private void Browse()
    {
        using (var dialog = new FolderBrowserDialog())
        {
            dialog.Description = "Choose a folder for the RAYVIDZ application.";
            dialog.SelectedPath = installPath.Text;
            if (dialog.ShowDialog(this) == DialogResult.OK) installPath.Text = dialog.SelectedPath;
        }
    }

    private static string DetectGpu()
    {
        string[] candidates = {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe"),
            "nvidia-smi.exe"
        };
        foreach (var candidate in candidates)
        {
            try
            {
                var start = new ProcessStartInfo(candidate, "--query-gpu=name,memory.total --format=csv,noheader") {
                    UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true
                };
                using (var process = Process.Start(start))
                {
                    if (process == null) continue;
                    if (!process.WaitForExit(4000)) { process.Kill(); continue; }
                    string output = process.StandardOutput.ReadToEnd().Trim();
                    if (process.ExitCode == 0 && !String.IsNullOrWhiteSpace(output)) return "Detected NVIDIA GPU: " + output.Replace(Environment.NewLine, "; ");
                }
            }
            catch { }
        }
        return "NVIDIA GPU/driver was not detected. RAYVIDZ can install, but rendering may use slower software paths.";
    }

    private void Install()
    {
        if (!Directory.Exists(sourceRoot) || !File.Exists(Path.Combine(sourceRoot, "backend", "main.py")))
        {
            MessageBox.Show(this, "This setup app must stay beside the RAYVIDZ package folder.", "Package not found", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        if (String.IsNullOrWhiteSpace(installPath.Text))
        {
            MessageBox.Show(this, "Choose an install folder first.", "Install folder required", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return;
        }
        string script = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "Install-RAYVIDZ.ps1");
        if (!File.Exists(script))
        {
            MessageBox.Show(this, "Install-RAYVIDZ.ps1 is missing beside this setup app.", "Installer file missing", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }

        installButton.Enabled = false;
        startButton.Enabled = false;
        tokensButton.Enabled = false;
        progress.Visible = true;
        log.AppendText(Environment.NewLine + "Starting setup…" + Environment.NewLine);
        var command = "& '" + script.Replace("'", "''") + "' -SourceRoot '" + sourceRoot.Replace("'", "''") + "' -InstallRoot '" + Path.GetFullPath(installPath.Text).Replace("'", "''") + "'";
        if (remoteAccess.Checked) command += " -RemoteAccess";
        if (installNarration.Checked) command += " -InstallNarration";
        var startInfo = new ProcessStartInfo("powershell.exe", "-NoLogo -NoProfile -ExecutionPolicy Bypass -Command \"" + command.Replace("\"", "`\"") + "\"") {
            UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true,
            WorkingDirectory = sourceRoot, StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        installProcess = new Process { StartInfo = startInfo, EnableRaisingEvents = true };
        installProcess.OutputDataReceived += (s, e) => AppendLog(e.Data);
        installProcess.ErrorDataReceived += (s, e) => AppendLog(e.Data);
        installProcess.Exited += (s, e) => BeginInvoke((Action)FinishInstall);
        try
        {
            installProcess.Start();
            installProcess.BeginOutputReadLine();
            installProcess.BeginErrorReadLine();
        }
        catch (Exception ex)
        {
            installButton.Enabled = true;
            progress.Visible = false;
            MessageBox.Show(this, ex.Message, "Could not start setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private void AppendLog(string line)
    {
        if (String.IsNullOrEmpty(line) || IsDisposed) return;
        try { BeginInvoke((Action)(() => log.AppendText(line + Environment.NewLine))); } catch { }
    }

    private void FinishInstall()
    {
        progress.Visible = false;
        installButton.Enabled = true;
        bool success = installProcess != null && installProcess.ExitCode == 0;
        startButton.Enabled = success;
        tokensButton.Enabled = success && remoteAccess.Checked;
        if (success)
        {
            log.AppendText("Setup finished. The install log is in %LOCALAPPDATA%\\RayVidz\\installer\\install.log." + Environment.NewLine);
            MessageBox.Show(this, "RAYVIDZ is installed. Use Start RAYVIDZ to launch it, or open the desktop shortcut.", "Setup complete", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        else
        {
            log.AppendText("Setup did not complete. Review the last error above and the installer log." + Environment.NewLine);
            MessageBox.Show(this, "Setup did not complete. Review the progress log for the missing requirement or installation error.", "Setup stopped", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
        if (installProcess != null) { installProcess.Dispose(); installProcess = null; }
    }

    private void StartRayVidz()
    {
        string script = Path.Combine(Path.GetFullPath(installPath.Text), "start.ps1");
        if (!File.Exists(script)) { MessageBox.Show(this, "start.ps1 was not found in the install folder."); return; }
        Process.Start(new ProcessStartInfo("powershell.exe", "-NoLogo -NoProfile -ExecutionPolicy Bypass -File \"" + script + "\"") { UseShellExecute = true, WorkingDirectory = Path.GetDirectoryName(script) });
    }

    private void ShowTokens()
    {
        string script = Path.Combine(Path.GetFullPath(installPath.Text), "installer", "Show-RAYVIDZ-Tokens.ps1");
        string root = Path.GetFullPath(installPath.Text);
        if (!File.Exists(script)) { MessageBox.Show(this, "Token display script was not found."); return; }
        var start = new ProcessStartInfo("powershell.exe", "-NoLogo -NoProfile -ExecutionPolicy Bypass -File \"" + script + "\" -InstallRoot \"" + root + "\"") {
            UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        try
        {
            using (var process = Process.Start(start))
            {
                if (process == null) return;
                string output = process.StandardOutput.ReadToEnd();
                string error = process.StandardError.ReadToEnd();
                process.WaitForExit();
                if (process.ExitCode != 0) { MessageBox.Show(this, error, "Could not read access tokens", MessageBoxButtons.OK, MessageBoxIcon.Error); return; }
                using (var dialog = new TokenDialog(output)) dialog.ShowDialog(this);
            }
        }
        catch (Exception ex) { MessageBox.Show(this, ex.Message, "Could not read access tokens", MessageBoxButtons.OK, MessageBoxIcon.Error); }
    }

    private void OpenRemoteGuide()
    {
        string guide = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "REMOTE_ACCESS.md");
        if (!File.Exists(guide)) { MessageBox.Show(this, "REMOTE_ACCESS.md is missing beside the setup app."); return; }
        Process.Start(new ProcessStartInfo(guide) { UseShellExecute = true });
    }
}

internal sealed class TokenDialog : Form
{
    public TokenDialog(string output)
    {
        Text = "RAYVIDZ access tokens";
        StartPosition = FormStartPosition.CenterParent;
        Size = new Size(700, 310);
        BackColor = Color.FromArgb(17, 21, 27);
        ForeColor = Color.FromArgb(236, 239, 235);
        var warning = new Label { Text = "Keep these tokens private. The browser token signs into the studio; the agent token authorizes RAYVIDZ agent API calls.", Location = new Point(18, 16), Size = new Size(650, 45), ForeColor = Color.FromArgb(247, 196, 116) };
        Controls.Add(warning);
        var lines = output.Split(new[] { "\r\n", "\n" }, StringSplitOptions.RemoveEmptyEntries);
        AddTokenRow("Browser", lines.Length > 0 ? lines[0].Replace("Browser access token: ", "") : "", 75);
        AddTokenRow("Agent API", lines.Length > 1 ? lines[1].Replace("Agent API token: ", "") : "", 145);
        var close = new Button { Text = "Close", Location = new Point(560, 220), Size = new Size(105, 34) };
        close.Click += (s, e) => Close();
        Controls.Add(close);
    }

    private void AddTokenRow(string title, string value, int y)
    {
        var label = new Label { Text = title, Location = new Point(18, y), Size = new Size(95, 24) };
        var field = new TextBox { Text = value, Location = new Point(112, y - 2), Size = new Size(445, 28), ReadOnly = true, UseSystemPasswordChar = true, BackColor = Color.FromArgb(11, 14, 18), ForeColor = Color.FromArgb(222, 229, 224) };
        var copy = new Button { Text = "Copy", Location = new Point(570, y - 3), Size = new Size(95, 30) };
        copy.Click += (s, e) => { Clipboard.SetText(value); MessageBox.Show(this, title + " token copied to the clipboard."); };
        Controls.Add(label);
        Controls.Add(field);
        Controls.Add(copy);
    }
}
