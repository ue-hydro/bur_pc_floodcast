#!/usr/bin/env python3
"""Equations of the "Models" page: LaTeX here -> MathML in src/floodcast/operational/site_models_eq.py.

MathML is drawn by the browser itself, so the page needs no outside service and no JavaScript.
Run after editing EQ (needs pandoc):   python3 tools/build_models_eq.py
"""
import re
import subprocess
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src/floodcast/operational/site_models_eq.py"
EQ = {
    # rainfall
    "rain_hru": r"P_{m,i}(t)=\sum_{c} w_{ic}\,p_{m,c}(t),\qquad \overline{P}_m(t)=\frac{\sum_{i=1}^{29} A_i\,P_{m,i}(t)}{\sum_{i=1}^{29} A_i}",
    "rain_total": r"R_m=\sum_{t=1}^{120}\overline{P}_m(t)\,\Delta t,\qquad \Delta t=1\ \mathrm{h}",
    # SUMMA
    "richards": r"\frac{\partial \theta_{\mathrm{liq}}}{\partial t}+\frac{\rho_{\mathrm{ice}}}{\rho_{\mathrm{liq}}}\frac{\partial \theta_{\mathrm{ice}}}{\partial t}=-\frac{\partial q}{\partial z}-E_r,\qquad q=-K(\psi)\,\frac{\partial \psi}{\partial z}+K(\psi)",
    "vg_theta": r"\theta(\psi)=\theta_r+(\theta_s-\theta_r)\left[1+(\alpha\psi)^{n}\right]^{-m},\qquad m=1-\frac{1}{n}",
    "vg_k": r"K(\psi)=K_s\,\frac{\left\{1-(\alpha\psi)^{n-1}\left[1+(\alpha\psi)^{n}\right]^{-m}\right\}^{2}}{\left[1+(\alpha\psi)^{n}\right]^{m/2}}",
    "sat_area": r"s=\frac{W_{\mathrm{liq}}}{0.995\,(\theta_s z_r-W_{\mathrm{ice}})},\qquad f_{\mathrm{inf}}=1-e^{-q_s(1-s)}",
    "green_ampt": r"i_{\max}=K_s\left[1+\left(1-\frac{d_f}{D}\right)\frac{\psi_f}{d_f}\right],\qquad d_f=z_r\,\frac{W_{\mathrm{liq}}}{\theta_s z_r-W_{\mathrm{ice}}}",
    "runoff": r"I=f_{\mathrm{inf}}\,\min(P,\,i_{\max}),\qquad R_s=P-I",
    "energy": r"C\,\frac{\partial T}{\partial t}-\rho_{\mathrm{ice}}L_f\,\frac{\partial \theta_{\mathrm{ice}}}{\partial t}=-\frac{\partial F}{\partial z}",
    "ball_berry": r"g_s=g_0+m_p\,\frac{A_n}{c_s}\,h_s\,p,\qquad \beta=\sum_j f_j\,\min\!\left[1,\max\!\left(0,\frac{\theta_j-\theta_w}{\theta_c-\theta_w}\right)\right]",
    "aquifer": r"\frac{dS}{dt}=q_{\mathrm{drain}}-q_b,\qquad q_b=q_0\left(\frac{S}{S_0}\right)^{b}",
    "gamma": r"w_j=\Gamma_k\!\left(\frac{j\,\Delta t}{\tau}\right)-\Gamma_k\!\left(\frac{(j-1)\,\Delta t}{\tau}\right),\qquad \overline{t}=k\,\tau",
    # mizuRoute
    "kw": r"\frac{\partial Q}{\partial t}+c_k\,\frac{\partial Q}{\partial x}=0,\qquad c_k=\frac{5}{3}\,\frac{S_0^{0.3}\,Q^{0.4}}{B^{0.4}\,n^{0.6}}",
    "dam": r"Q_{\mathrm{down}}(t)=Q_{\mathrm{routed}}(t)+r\sum_{d} A_d",
    # calibration
    "kge": r"\mathrm{KGE}=1-\sqrt{(r-1)^2+(\alpha-1)^2+(\beta-1)^2},\qquad \alpha=\frac{\sigma_{\mathrm{sim}}}{\sigma_{\mathrm{obs}}},\quad \beta=\frac{\mu_{\mathrm{sim}}}{\mu_{\mathrm{obs}}}",
    "hfv": r"H=\frac{\sum_{d\in D_{90}} Q_{\mathrm{sim}}(d)}{\sum_{d\in D_{90}} Q_{\mathrm{obs}}(d)},\qquad D_{90}=\{d:\ Q_{\mathrm{obs}}(d)\ge P_{90}\}",
    "low_rec": r"L=1-\left|\ln\frac{\overline{Q}_{\mathrm{sim}}^{\,30}+0.02}{\overline{Q}_{\mathrm{obs}}^{\,30}+0.02}\right|,\qquad R=1-\frac{1}{M}\sum_{p,\ell}\left|\ln\frac{\rho_{\mathrm{sim}}}{\rho_{\mathrm{obs}}}\right|,\qquad \rho=\frac{Q(t_p+\ell)+0.05}{Q(t_p)+0.05}",
    "obj_g": r"F_G=0.35\,\mathrm{KGE}(Q)+0.10\,\mathrm{KGE}(\sqrt{Q})+0.10\,(1-|H-1|)+0.15\,\mathrm{KGE}(\ln(Q+0.05))+0.15\,L+0.15\,R-2\max(0,\,0.35-\mathrm{KGE}(Q))",
    "obj_a": r"F_A=0.50\,\mathrm{KGE}(Q)+0.20\,\mathrm{KGE}(\sqrt{Q})+0.15\,\mathrm{KGE}(\ln(Q+1))+0.15\,(1-|H-1|)",
    "obj": r"F=0.8\,F_G+0.2\,F_A",
    "dds": r"p_k=1-\frac{\ln k}{\ln N},\qquad x_j^{\mathrm{new}}=x_j^{\mathrm{best}}+0.2\,\bigl(x_j^{\max}-x_j^{\min}\bigr)\,\mathcal{N}(0,1)",
    # tide
    "tide_hw": r"z_{\mathrm{HW}}(t+1.69\ \mathrm{h})=0.666+1.249\,z^{\mathrm{mouth}}_{\mathrm{HW}}(t),\qquad z_{\mathrm{LW}}(t+2.39\ \mathrm{h})=-0.227+0.604\,z^{\mathrm{mouth}}_{\mathrm{LW}}(t)",
    "tide_join": r"z(t)=z_a+(z_b-z_a)\,\frac{1-\cos(\pi\varphi^{\,s})}{2},\qquad \varphi=\frac{t-t_a}{t_b-t_a}",
    # FLUXOS
    "swe_mass": r"\frac{\partial h}{\partial t}+\frac{\partial (hu)}{\partial x}+\frac{\partial (hv)}{\partial y}=q_{\mathrm{in}}",
    "swe_x": r"\frac{\partial (hu)}{\partial t}+\frac{\partial}{\partial x}\!\left(hu^2+\tfrac{1}{2}gh^2\right)+\frac{\partial (huv)}{\partial y}=-gh\,\frac{\partial z_b}{\partial x}-\frac{g\,n^2\,u\sqrt{u^2+v^2}}{h^{1/3}}+\frac{\partial \tau_{xy}}{\partial y}",
    "swe_y": r"\frac{\partial (hv)}{\partial t}+\frac{\partial (huv)}{\partial x}+\frac{\partial}{\partial y}\!\left(hv^2+\tfrac{1}{2}gh^2\right)=-gh\,\frac{\partial z_b}{\partial y}-\frac{g\,n^2\,v\sqrt{u^2+v^2}}{h^{1/3}}+\frac{\partial \tau_{xy}}{\partial x}",
    "turb": r"\tau_{xy}=\nu_t h\left(\frac{\partial u}{\partial y}+\frac{\partial v}{\partial x}\right),\qquad \nu_t=0.07\,u_*h+\nu,\qquad u_*=\frac{\sqrt{g}\,n\,\sqrt{u^2+v^2}}{h^{1/6}}",
    "roe": r"\mathbf{F}_{i+1/2}=\mathbf{F}\!\left(\frac{\mathbf{U}_L+\mathbf{U}_R}{2}\right)-\frac{1}{2}\,\mathbf{R}\,|\mathbf{\Lambda}|\,\mathbf{R}^{-1}(\mathbf{U}_R-\mathbf{U}_L)",
    "hydrostatic": r"z_b^{*}=\max(z_{b,L},\,z_{b,R}),\qquad h_{L}^{*}=\max(0,\ \eta_{L}-z_b^{*}),\qquad h_{R}^{*}=\max(0,\ \eta_{R}-z_b^{*})",
    "ritter": r"q_{\mathrm{front}}=\min\!\left(0.296\,\Delta\eta\,\sqrt{g\,\Delta\eta},\ \frac{h\,\Delta x}{2\,\Delta t}\right)",
    "friction": r"\mathbf{q}^{\,t+\Delta t}=\frac{\mathbf{q}^{*}}{1+\Delta t\,\dfrac{g\,n^2\,|\mathbf{q}^{*}|}{h^{7/3}}}",
    "cfl": r"\Delta t=C\,\min_{\mathrm{cells}}\left(\frac{\Delta x}{|u|+\sqrt{gh}},\ \frac{\Delta x}{|v|+\sqrt{gh}}\right),\qquad C=0.5",
}


def main() -> None:
    src = "\n\n".join(f"$${tex}$$" for tex in EQ.values())
    html = subprocess.run(["pandoc", "-f", "markdown", "-t", "html", "--mathml", "--wrap=none"],
                          input=src, text=True, capture_output=True, check=True)
    if html.stderr.strip():
        raise SystemExit(html.stderr)
    found = re.findall(r"<math .*?</math>", html.stdout, flags=re.S)
    if len(found) != len(EQ):
        raise SystemExit(f"{len(found)} equations converted, {len(EQ)} expected")
    lines = ['"""MathML of the equations on the Models page. Written by tools/build_models_eq.py: do not edit."""', "", "MML = {"]
    for key, mml in zip(EQ, found, strict=True):
        mml = re.sub(r"<semantics>(.*)<annotation.*?</annotation></semantics>", r"\1", mml, flags=re.S)
        mml = mml.replace(' xmlns="http://www.w3.org/1998/Math/MathML"', "")
        # upright words: one <mi> per word (browsers ignore <mstyle mathvariant>); unary minus after "="
        mml = re.sub(r'<mstyle mathvariant="normal">((?:<mi>[^<]+</mi>)+)</mstyle>',
                     lambda m: f'<mi mathvariant="normal">{re.sub("<[^>]+>", "", m.group(1))}</mi>', mml)
        mml = mml.replace("<mo>=</mo><mo>−</mo>", '<mo>=</mo><mo form="prefix">−</mo>')
        lines.append(f"    {key!r}: {mml!r},")
    OUT.write_text("\n".join([*lines, "}", ""]), encoding="utf-8")
    print(OUT, len(EQ), "equations", OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
