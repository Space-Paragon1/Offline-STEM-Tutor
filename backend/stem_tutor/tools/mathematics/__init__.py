"""Symbolic math tools: solving, simplifying and calculus, computed by SymPy.

``text``    finds the expression inside a question (no SymPy import)
``tools``   the :class:`~stem_tutor.tools.base.Tool` classes
``client``  sends work to a separate process and kills it if it takes too long
``worker``  that process: reads JSON requests, writes JSON answers
``parser``  turns text into SymPy expressions without ``eval``
``engine``  does the math and writes the steps
"""
