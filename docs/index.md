---
title: Offline STEM Tutor
description: A tutor for computer science, chemistry, math and physics that runs on your own computer and shows its working. Free for Windows, macOS and Linux.
hide: [navigation, toc]
---

<div class="home" markdown>

<section class="home-hero" markdown>
<div class="home-pitch" markdown>

# A STEM tutor that shows its working, on your own computer

Ask about computer science, chemistry, math or physics. After setup it needs no internet,
and your questions and notes never leave your computer.

<p class="home-actions">
<a class="home-button" id="download-button" href="#download">Download the app</a>
<a href="quick-start/">Read the quick start</a>
</p>

Free and open source, for Windows, macOS and Linux.

</div>
<figure class="home-sheet">
<div class="home-working">
<p class="home-question">A 2 kW kettle heats 1.5 kg of water from 20 °C to 100 °C. How long does it take?</p>
<p>ΔT = 80 K, P = 2 kW = 2000 W, m = 1.5 kg, c = 4186 J/(kg·K)</p>
<p>Q = m × c × ΔT<br>= 1.5 kg × 4186 J/(kg·K) × 80 K<br>= 502320 J</p>
<p>t = Q / P = 502320 J / 2000 W</p>
<p class="home-answer">t = 251.16 s</p>
</div>
<figcaption>The tutor's own working for this question. It calculates it exactly, with no language model.</figcaption>
</figure>
</section>

<section markdown>

## Download

<ul class="home-downloads">
<li data-system="windows"><a href="{{ download }}/Offline.STEM.Tutor_{{ release }}_x64-setup.exe">Windows</a><span>Windows 10 or 11, 67 MB</span></li>
<li data-system="mac"><a href="{{ download }}/Offline.STEM.Tutor_{{ release }}_aarch64.dmg">macOS</a><span>Apple Silicon (M1 or later), 123 MB</span></li>
<li data-system="linux"><a href="{{ download }}/Offline.STEM.Tutor_{{ release }}_amd64.deb">Linux</a><span>Debian 12, Ubuntu 22.04 or later, 159 MB</span></li>
</ul>

Version {{ release }}. The installers aren't signed yet, so Windows and macOS warn you the first
time: [how to open the app](quick-start.md#desktop-app). On another system, or with Python 3.10
or newer, [install it with pip](quick-start.md#install-with-python).

Calculations work straight away. For open questions, the app offers to download a language
model once, 0.5 to 2.4 GB depending on your computer.

</section>

<section markdown>

## See it work

<figure class="home-demo">
<a href="images/demo.gif"><img id="demo" src="images/demo-still.png" data-still="images/demo-still.png" data-moving="images/demo.gif" width="1400" height="825" alt="The app answering a physics question: a 1000 kg car reaching 72 km/h in 10 seconds needs a force of 2000 newtons, with three steps of working."></a>
<button type="button" id="demo-button" hidden>Play the 20-second demo</button>
<figcaption>Recorded without a language model, so every answer in it is calculated.</figcaption>
</figure>

</section>

<section class="home-pair" markdown>
<div markdown>

## Calculated, not guessed

Equations, physics problems, molar masses, pH, integrals and algorithm complexity go to
exact tools, and the answer is labelled with the tool that worked it out. It draws
molecules and names their functional groups, too.

Everything else goes to a language model on your computer. Small models make mistakes, so
we [publish their scores](EVALUATION.md). Check important answers.

</div>
<img src="images/molecule.png" width="1600" height="1013" loading="lazy" alt="Aspirin's structure in the app, with its formula, molar mass and functional groups, in dark mode.">
</section>

<section class="home-pair home-pair-reversed" markdown>
<div markdown>

## Practice that knows what to ask next

Answer questions, get them marked with an explanation, and see which skills to review and
when. If you're stuck, hints build up one step at a time instead of giving the answer away.

Add your own PDFs and notes, and the tutor searches them and shows the passages it used.

</div>
<img src="images/progress.png" width="1600" height="1013" loading="lazy" alt="The progress page: mastery for five physics skills, with waves suggested next.">
</section>

<section class="home-more" markdown>
<div markdown>

## For a classroom

Run it on one computer and let the class use it over the local network, with no accounts.
Teachers can set skills with a due date and see totals for the class, never for one student.
[Set up a classroom](CLASSROOM.md)

</div>
<div markdown>

## For developers

Add tools and lessons as Python packages, use the tools from other AI apps through
MCP, or call the HTTP API. The code is under the MIT licence.
[Write a plugin](PLUGINS.md)

</div>
</section>

</div>
