# Split+ source code

Split+ by AC GUPTA splits textbooks, question banks and sample-paper books
(scanned or digital) into one clean PDF per chapter, paper or marking scheme,
after checking the scan for missing, repeated, turned or blank pages.

**This repository holds the source code of each released version, one commit
and one tag (`v<version>`) per release.** It is published so that the Split+
installer meets the licence of PyMuPDF, which Split+ uses.

- **Download the app:** [split-plus-releases](https://github.com/acgupta-gh/split-plus-releases/releases)
- **Licence:** GNU Affero General Public License 3.0, see [LICENSE](LICENSE).
  Split+ comes with NO WARRANTY. The licences of the software it includes
  (Python, PyMuPDF, Qt for Python, OpenCV, NumPy, PyWinRT and others) are in
  [THIRD-PARTY-LICENCES.txt](THIRD-PARTY-LICENCES.txt).
- **Questions or problems:** open an issue in
  [split-plus-releases](https://github.com/acgupta-gh/split-plus-releases/issues).

## Run and build

Windows 10 or 11, Python 3.14.

    pip install -r requirements.txt
    python -m splitplus                 # run from source
    python -m pytest tests              # tests (set QT_QPA_PLATFORM=offscreen to keep windows hidden)
    python tools/build.py               # installer; also needs PyInstaller and Inno Setup 6

Text recognition uses the OCR built into Windows (Windows.Media.Ocr), so
nothing is downloaded while Split+ runs.
