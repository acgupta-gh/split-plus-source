# Changelog

Split+ by AC GUPTA. Newest first. The version comes from `splitplus/appinfo.py`
only; `tests/test_release.py` fails if this file, the installer script and
appinfo disagree. Mark an entry "unreleased" until it ships.

## [2.28.0] - 2027-01-02

Six small fixes on the screens. How chapters and parts are found, how the PDFs are written and how your books are kept are
exactly as in 2.27.0.

- **"It's fine" on a page warning.** In Pages > Bad pages every warning has this button (also in its right-click menu): the
  warning goes off the list and out of the count, and stays off next time. It moves to "Looked at by you, and fine", with
  "Take back". Another problem on the same page is still shown.
- **One answer everywhere.** A page question you answered with "Leave it" goes from the bad pages too.
- **The folder of "Only what I pick" says what is in it:** "Picked parts - Theory", "Picked parts - Theory and Exercises",
  "Picked parts - Mixed" for four kinds or more. Another pick goes to a folder of its own. Folders you have already stay as they are.
- **One column for one kind** in "Only what I pick": a chapter that says "Exercise" where the others say "Exercises" is no
  longer left out when you tick the kind.
- **"The parts are done" is said only when they are,** not while Split+ is still looking for parts.
- **After an export, bad pages that are left are named.** It said "Nothing. Every page and every start was checked." beside them.
- Checks: full (tools.checks)

## [2.27.0] - 2027-01-01

- **No false parts from the captions beside QR codes.** "Scan for Additional Practical Problems and / Missing Value Questions",
  printed on two lines, was cut as if "Missing Value Questions" began there.
- **A "Points to Remember" box in the middle of the theory no longer cuts the theory in two.** Where the numbered
  illustrations simply go on after it, it is part of the theory.
- **"Part A" and "Part B" of the past questions at the back are found** also where the heading stands at the very top of its page.
- **Split+ compares each chapter with the rest of the book, and asks about a part that does not fit:** a kind the chapter has
  already, one out of the usual order, or one that no other chapter has. It asks; it never moves or removes anything by itself.
  Most books bring no such question; one that repeats its question types under every topic can bring several in a chapter.
- A book that is open already is searched for its parts again after this update. What you marked or named stays.
- Changed on purpose in the locked parts: finding parts (false parts in a book of a new layout, all marked as sure)
- Checks: full (tools.checks)

## [2.26.0] - 2027-01-01

- **A chapter that opens with a list of its own topics is found.** That first page was taken for a second contents page, and
  the whole chapter went into the front pages without a word (160 pages in one book).
- **Nothing the contents page lists is missing without a question.** A listed chapter that cannot be found is always asked
  about, also in a book with only one or two chapters, and so is a long stretch of pages before the first chapter.
- **More chapters stand where they belong:** in books whose contents page prints only where a chapter ends, in books where a few
  page numbers were misread, and where chapter 1 opens with a drawing that has a box headed "Contents".
- **The start page shows what is in work and what is finished.** A book in work says what is left, a finished one when it was
  exported and how many files it gave, with a button for its folder. Two books that look alike show their file names.
- **Take a book off the list from the start page:** the x beside it, Del, or a right click. You are asked first if changes of
  yours would be lost. The PDF and your history are not touched.
- A book of which only picked parts were saved says so, and no longer looks as if nothing was done.
- A book that is open already keeps its chapters as they are: press F5 in it to have them found again.
- Changed on purpose in the locked parts: finding chapters (a listed chapter was lost without a word)
- Checks: full (tools.checks)

## [2.25.0] - 2026-12-31

All of this is on the new screens. Nothing was taken away, and every key does what it did.

- **A simpler bar: Chapters, Parts, Pages, Export.** Each shows how much is left in it, or a tick. One line under it holds the
  views of that place: one by one or as a table, the whole book or chapter by chapter, all pages or bad pages.
- **Questions come in that order too:** first all about chapters, then parts, then pages.
- **All parts of the book in one table (W):** chapters down the side, kinds of part across the top, the page each begins on.
  A part that most other chapters have is marked "not found"; press it and Split+ shows the pages where it most likely is.
  Press its heading, then Enter. "Not in this chapter" is remembered for the book.
- **A start page:** split a book, cut one chapter into parts, join PDFs, or collect one chapter from many books. The house at
  the left opens it; Esc goes back to the book.
- **One menu** for History, settings, dark look, keys, help and the old screens (F12).
- "Rename in every chapter" opens the new table. Z and the mouse wheel enlarge a page there too.
- In All pages the page picked last could stand a little below the edge of the window.
- Checks: full (tools.checks)

## [2.24.0] - 2026-12-31

- **Parts that begin half-way down a page are found.** Split+ now reads the whole of every scanned page. Before, it read
  only a few lines from the top, and on tinted paper it stopped there: in one book it found 28 of 49 parts, now all 49.
- **The cut goes in the white above a heading and the picture beside it.** In books with an icon beside the heading the last
  answer of the part before could land in the wrong file.
- **Books that are open are looked at again.** What is new is marked "new"; your lines, names and chapter starts stay.
- **The banner "QUESTIONS" goes with the first part of questions** and is no longer the last line of the theory.
- A PC without Windows text recognition no longer loses scanned pages that carry their own text.
- The first look through a scanned book takes a little longer (about 40 seconds more for 640 pages); it is kept afterwards.
- Checks: full (tools.checks)

## [2.23.0] - 2026-12-31

All of this is on the new screens.

- **Export only what you pick.** Export > "Only what I pick" opens a table of ticks: chapters down the side, kinds of part
  across the top, and whole chapters too. Each picked part becomes a file of its own that carries its chapter's name, or one
  PDF for each kind. They go into a folder of their own; your full export is not touched.
- **A chapter can start part-way down a page.** Press the place on the large page, or use Shift+Up and Shift+Down. The line
  goes to the nearest white space, never through print. The chapter before then ends there. It works for a new chapter and in
  the table too, is one step for Ctrl+Z, and is remembered for the book. Only one chapter can begin on a page.
- **Enlarge a page:** Z, the mouse wheel, or the button under it. The line can be placed there too.
- **Take a name from the page:** press T, then the heading. Its words go into the name box; Enter keeps them.
- **The export says about how long it still needs.**
- **All parts counts the chapters only.** What comes after the last chapter has rows and a switch of its own.
- **The Welcome guide describes the new screens.**
- "Show it large" in All pages is now called "Show it with its chapter".
- Checks: full (tools.checks)

## [2.22.0] - 2026-12-31

- **Open books are looked at again for parts.** When an update of Split+ finds more parts, books that are still open get
  them too. Your lines, names and chapter starts stay. What is new is marked "new" in the parts check. Every part that is
  found is cut, also in a chapter where you drew a line yourself.
- **"Competency-Based" is a part of its own** and no longer called "Case-Based".
- **After the chapters.** Old exam papers, practical work and appendices behind the last chapter stand in a group of
  their own, and are not counted as chapters. One switch saves all of it or none of it. Right-click a chapter and
  choose "Chapters end here" where Split+ did not see it by itself. It is remembered for the book.
- **All front pages can be looked at in the table,** with Left and Right or by pressing a small page.
- **A damaged PDF of a few pages could close Split+** while its parts were looked for. Fixed.
- Checks: full (tools.checks)

## [2.21.0] - 2026-12-30

- **Check the parts of every chapter (new screens).** After the chapter starts, Split+ shows one chapter at a time with
  all its parts side by side. Enter says they are right. Names, joins, moves, new parts and parts to leave out can be
  corrected from there, and you come back to the same chapter. It also says when a chapter lacks a part that the others
  have. "Skip this check" leaves it out for this book.
- **Any page can be shown large (new screens):** press its small picture, or choose "Show it large". The pages before
  the first chapter too.
- **Material after the last chapter is an appendix.** Where the book's own contents list gives it no chapter number and
  its own page numbers, its files are named "Appendix 01" and no longer "Ch-08". Its "Part A" and "Part B" are parts
  of it, not chapters.
- **More parts are found:** headings printed white on a dark or grey bar, "Short Question Answers", "Self Practice
  Questions", "Solutions for Practice Questions" and others. Fewer false parts on pages of answers.
- **A part no longer begins in the middle of its own heading** in scans that hold the heading twice.
- Checks: full (tools.checks)

## [2.20.1] - 2026-12-29

All on the new screens, found by working through a book of 638 pages.

- **Turning a page twice turns that page.** At a part, the first turn could take you to the chapter's first page, and
  the second turn then turned that one. The page you turned now stays in front until you go on.
- **Ctrl+Z in a name box** gives the keys back to the screen. Before, the next key could be typed into another
  chapter's name.
- **Undo goes to the change it takes back**, also when that change was made in All pages.
- **A message no longer covers an open menu.** It waits until the menu is closed.
- **Adding a big book no longer stops the window** for some seconds.
- Checks: quick (screens only; chapter finding and export unchanged since 2.20.0)

## [2.20.0] - 2026-12-29

- **New screens, beside the ones you know.** Split+ opens as before. The button "New screens (F12)" at the top, or the
  key F12, changes to them; "Old screens" or F12 changes back. The book, your changes and Undo stay the same on both,
  and so do the files that are made. Split+ opens next time on the screens you left it on.
- **On the new screens** the questions come first, then every chapter to look at, with its pages large in the middle.
  Enter says yes and goes to the next one. A table of all chapters (Tab), all pages (G), all parts (W), bad pages (B),
  History, By chapter and the settings open from the same bar. The "?" key lists every key.
- **Names of parts:** a small slip in a part's name is mended with Enter.
- **The message about a book that looks like one already split** reads properly.
- Checks: full (tools.checks)

## [2.19.0] - 2026-12-28

- **Folders by part.** When parts are saved as files, Output > More now lets you choose where they go. By chapter: a
  folder for each chapter with its parts, as before. By part: a folder for each part, for example "MCQs", with one
  file for each chapter, named after the chapter ("Ch-04 - Goodwill"). Both: the two side by side; the part files then
  take up twice the space. By chapter stays the choice until you change it, and its files are named as before.
- **Shift+Up and Shift+Down in Review** move the picked part line to the next white space on the page.
- **Shift+F2 in Review** names the chapter also while a part is picked.
- **A message no longer covers the buttons in Review.**
- **"Split this chapter":** type the page and press Enter.
- Checks: full (tools.checks)

## [2.18.1] - 2026-12-27

- **A disk that fails for a moment no longer costs you pages.** If the drive could not be read while an
  export was copying pages, white pages could go into the files, over good older ones too, and Split+ said
  "done". The export now stops and says that the book can no longer be read; files not yet replaced stay
  as they were. The same for joining PDFs and for By chapter, and when another program changes the
  book during an export.
- **One damaged page no longer stops the export.** Every chapter is written. A picture of the damaged page
  stands in its place or, when nothing of it can be drawn, a page that says so; the result names it.
- **A damaged page is not taken for a blank one.** Such a page often shows as white paper and was left out
  without a word. It is now kept and named in Needs you. Real blank pages are left out as before.
- **A book with a damaged form list or a missing page** is exported as it should be, or the reason is said.
- Checks: full (tools.checks)

## [2.18.0] - 2026-12-27

- **One file for each kind of part.** Where a chapter goes MCQs, Assertion-Reason, MCQs again and so
  on, tick "One file" beside the kind in the Parts plan (W): each chapter then gets one MCQs file
  with all its MCQs, in the book's order, and a bookmark for each part. Off at first; it is one
  Undo step and is remembered with the book.
- **History finds chapters and parts, not only books.** Type "ledger", "ch 4" or "mcqs goodwill":
  the files it finds are listed under their book. A click shows the file in its folder.
- **A book added again opens faster.** What Split+ read on its pages is kept (in its cache, on this PC
  only), so looking for the parts again after a restart takes a second or two. "Find chapters again"
  (F5) still reads everything afresh.
- **Closing asks while files are still being joined or copied**, and says what would be lost.
- **Stop on a book that is only waiting is at once**, and Stop also works while one bad page hangs.
- **The book list says it as it is:** "Changed since export" and "Not fully checked" in place of
  "Ready to export".
- **When Windows cannot read pictures of pages** (its text recognition is missing), Split+ says so
  and how to put it right, in place of only finding no chapters.
- **In a long scan, a damaged page that ends the reader no longer takes Split+ with it.** It is left
  unread and named.
- **A moved page and pages shared by two parts.** With shared pages set to be whole in both, a moved
  page could stop the export with "Unexpected problem", or leave a page out of one part's file and
  put it twice in the next. The parts now follow the chapter's own file; a move of the shared page
  itself is refused, with the reason.
- Checks: full (tools.checks)

## [2.17.0] - 2026-12-27

- **Two parts of the same kind can be told apart.** Where a chapter has, say, "Competency Based
  Questions" and "Case Study Based Questions", the chapter list, Review and the panel on the right
  show the heading printed in the book, and the Parts plan has a row for each, so each can have
  its own name.
- **Leave out one kind of part in every chapter, in one step.** Tick "Leave out" in the Parts plan,
  or right-click a part and choose "Leave out every…". The chapters' own files still hold those
  pages, and Ctrl+Z puts it back.
- **Pages that cannot be read are never passed over silently.** They are read again, and if that
  fails Split+ names them and asks about the parts beside them. A page whose picture is damaged
  is no longer taken for a blank page.
- **Your work stays yours.** "Join and find chapters" keeps a book with changes you have not
  exported; a chapter file that was waiting no longer takes the screen while you work on
  something else; a name you are typing is not wiped; a name such as "Competency Based
  Questions" stays as you typed it.
- **Exporting again is safer.** A file held for a moment by another program no longer stops the
  export. An old file that could not be removed because it was open is named, and goes at the
  next Replace. If the record of the last export cannot be read, nothing is written over. After
  an export that stopped half-way, "Only the missing files" goes on from there.
- "Open output folder" opens the folder of the book in front. The Parts plan says plainly where
  the pages of a kind that is not cut go.
- Checks: full (tools.checks)

## [2.16.1] - 2026-12-26

- **A long chapter name no longer stops the export of its parts.** Split+ shortens the name of
  that chapter's parts folder, only where Windows would have refused the path; every other
  name stays as it was. If the folder you export to is itself too deep, the message says that
  "Export chapters" still fits.
- **A part without a name is called "Part 1", "Part 2"...**, in its file name and its bookmark,
  instead of "Untitled".
- **By chapter: out-of-date copies are taken away.** When a book is exported again under new file
  names, Split+ removes its own older copies of that chapter once all the new ones are there,
  and says how many. A copy you changed, or that belongs to another book, is kept.
- **A page move that no longer works is said at once**, when a later change breaks it, and not
  only when you export. If only the parts are affected, "Export chapters" stays open.
- Half-written files left behind by a crash are cleared at the next export into that folder.
- Checks: full (tools.checks)

## [2.16.0] - 2026-12-25

- **"Export all ready" gives the true reason** when there is nothing to export: already split,
  files you changed, questions left, still being read. The summary of a run also keeps what
  each book's export had to say; before, those notes were lost.
- **A single export shows every note**, not only the first. Several notes stay in a box until
  you close it.
- **A change you undo is no longer a change.** Undo back to what you last exported and the book
  counts as exported again; closing or removing it asks nothing.
- **Chapters have a lasting "looked at" tick**, as parts do, and the list says how many are done.
  "Looks right", "Yes" and moving on in Review set it; a right-click takes it off.
- **All pages: "A chapter starts here"** (button, right-click, Ctrl+N) cuts at the page you
  picked and reads the chapter's name from it. The same button joins it back.
- **By chapter: gather one kind of part**, for example all MCQs of a chapter from every ticked
  book, as copies or one PDF. Books that have none, and missing files, are named.
- A part line a hair below a chapter's start no longer writes a sliver of a file.
- Menus stay whole inside a small window, and scroll when they are taller than it.
- Checks: full (tools.checks)

## [2.15.0] - 2026-12-24

- **The parts of a chapter are rows under it**, each with its picture, name, pages and a
  tick once you have looked at it. Pick one to see its first and last page, move where it
  starts or ends, rename it, join it with the part before, or open it in Review. The arrow
  keys walk through chapters and parts; every change is one Undo step.
- **What the list shows is what is cut.** Once you draw, name or move a part in a book,
  Ctrl+E, the ribbon's Export and "Export all ready" write every part the list shows, as
  "Export chapters + parts" does. Before, only the lines you drew yourself were cut.
  "Export chapters" still writes chapters only.
- **Leave a part out of the export:** right-click the part, or use the button beside it. It
  gets no file of its own; the chapter's own file keeps all its pages, and the files of the
  parts beside it do not change. If a later change brings its pages back, or takes others
  with it, Split+ says which pages.
- **A book opened again remembers more:** the pages you left out, the automatic fixes you
  undid, the questions you answered, the parts you left out, and the part lines of a chapter
  file you split.
- Renaming, renumbering or ticking a chapter whose start is in doubt no longer counts as
  an answer about where it begins: Split+ still asks.
- "Undo learned" on a book with a rescanned or straightened page brings back Split+'s own
  turns, blank-page removals and questions for those pages. They were lost before.
- A chapter begun inside the front pages is a chapter, and its parts are looked for.
- Long messages stay inside the window and are shown long enough to read.
- In Questions, the second half of a double click never answers the next card, also on a
  slow computer.
- Checks: full (tools.checks)

## [2.14.4] - 2026-12-23

- **By chapter: two books of the same name keep their own copies.** Copying one book's
  chapters no longer replaces the other book's file of the same name.
- **Your split history and earlier fixes are not lost when another program holds the
  file** (a virus scan, a backup). Split+ waits for it, says so, and keeps what you
  export meanwhile. A damaged record of your fixes is set aside, not written over.
- **Your settings no longer go back to the usual ones** when another program holds the
  settings file as Split+ starts. Yours come back by themselves, and a setting you
  change meanwhile is kept.
- **A page you replaced by a rescan no longer stops "Export chapters + parts".** A
  rescan is saved whole, so a part Split+ found part-way down that page begins at its
  top, and Split+ tells you.
- **Changes made while a book is being exported say why they wait**, instead of doing
  nothing. The chapter table and the parts plan stay open, so nothing you typed is lost.
- Checks: full (tools.checks)

## [2.14.3] - 2026-12-22

- **What you do while Split+ looks for parts is kept.** Names, numbers, ticks and
  removed chapters changed during the search, and Undo and Review's Cancel after it,
  no longer lose the parts found or your changes. Pages are read once: a change to
  the chapters no longer starts the long search again.
- **Chapter table:** a number you typed or cleared stays, and a chapter whose pages
  you change keeps its tick, its Part and its own part lines. Your numbers come back
  when the same book is opened again.
- **Replace is safer.** An export that stops half-way is recorded, so "Only the
  missing files" cannot mix old and new. If you changed an exported file yourself
  (your own notes), Split+ says so and asks before replacing it.
- **Colours stay as in the book.** On some books tints and watermarks came out paler
  or darker, a hidden layer could show, and buttons and fill-in boxes were in the
  first file only. The same for joined PDFs and "One PDF per chapter".
- Each export is now also compared with the book itself; a page that does not look
  the same is named in the result.
- **A scanned page Windows fails to read is read again.** Before, it was taken for an
  empty page, and a chapter could go to the wrong page and still be called sure. If a
  page stays unread, the chapters near it are under Questions and Split+ names the page.
- A renamed PDF opened just as Split+ starts is no longer called missing for a moment.
- Books made of thousands of little pictures export in seconds, not minutes, and
  reading pages for parts takes about a fifth less work.
- Checks: full (tools.checks)

## [2.14.2] - 2026-12-19
- **Scanned books export much faster.** Every smaller file is still checked page
  by page against the full one, but a scan that is the very same picture in both
  is no longer unpacked twice for it. A 408-page scan: 4 minutes to 36 seconds;
  with its parts as files, 8 minutes to about 1. The files are the same as before.
- Checks: full (tools.checks)

## [2.14.1] - 2026-12-19

- **Each part is listed once.** When a book you had split before was opened again,
  the headings Split+ found were shown as guesses beside your own lines for the
  same parts. A book exported by 2.13 or 2.14 and opened again would also have
  given extra part files holding only a heading. A guess that is the same part as
  a line of yours now gives way to it.
- A part line placed on a guess takes that guess's name.
- Checks: full (tools.checks)

## [2.14.0] - 2026-12-19

The window stays quick, your work is kept after closing, and fewer things to find.

- **No more freezing while a book is read.** The search for parts runs in helper
  processes of its own, so clicks are answered at once. It is also about twice
  as fast, and exporting is about a third faster, with the same files.
- **Unfinished work comes back.** Open books and every change not exported yet
  are kept a moment after each change and put back the next time Split+ starts.
  A book whose PDF was moved or renamed gets its changes back when you add it
  again; if its drive is not connected, they wait.
- **Keep a chapter whole:** right-click a chapter (an appendix, say) to leave it
  without parts.
- **Files deleted since the last export are noticed:** the book opens with your
  earlier choices, ready to split again, and Export can write only the missing
  files.
- **A safer Replace:** it lists what is overwritten, removed or missing first,
  never takes the files of chapters you left unticked, and never removes or
  writes over a file you have marked up without saying so.
- **Redo** (Ctrl+Y), beside Undo at the top; Undo now goes back 200 steps.
- **Simpler screens:** one name for Review, one question before export, a shorter
  Output tab, the Pages tab in working order (it comes forward with All pages),
  and the chapter menu in order.
- **Split in two** shows the last page of the first part and the first page of
  the second. **Straighten** turns the page the way you drag.
- **Fixed: a scan whose page sizes are off by a hair could not be exported in
  parts** ("CropBox not in MediaBox"): one such page stopped the whole export.
- Checks: full (tools.checks)

## [2.13.0] - 2026-12-18

Naming parts is quicker and safer (his report: "naming parts is not user friendly").

- **Naming one part no longer turns the chapter's other parts off.** Before, once
  you named, moved or placed one part in a chapter, only your own lines cut that
  chapter's files: the other parts Split+ had found quietly stopped being files.
  Now they keep cutting; a part goes away only when you delete it (and stays
  away when the parts are searched again) or untick its kind in the parts plan.
- **Parts for the whole book** (Chapters > Parts plan, or More in Review): each
  kind of part found in the book (MCQs, Short Answer, Answers...) is one row,
  named once and ticked to be cut into files or kept inside the chapter file as
  a bookmark, for every chapter at once. Chapters where your own lines say
  otherwise are listed, with "Make them follow" and "Review them". One Ctrl+Z
  puts the whole plan back; Cancel and Esc ask before throwing changes away.
- **One list of part names**, the same words in the 1-9 keys, the parts plan and
  the file names: Theory, MCQs, Assertion-Reason, Case-Based, Very Short Answer,
  Short Answer, Long Answer, Exercises, Answers (more in the name box: Missing
  Value, Competency...). Typing offers the list and takes the near name, so a
  typo does not end up in file names. Your old list moves to the new one; names
  of your own stay as you typed them.
- Review: the names are one to a row and never cut short; the chapter list is wider.
- Checks: full (tools.checks)

## [2.12.0] - 2026-12-18

Fewer wrong chapter starts, more chapters found on their own title page, and
better chapter names (from the second look at the books in the class folders).

- **No false start inside a chapter** from a running header printed in big
  type, a practice heading cut short differently on each page, the contents
  page's "Page 5 of 116" footer, a chapter's summary page before a blank page,
  a page number misread as a chapter's first page, or the opener's name printed
  again on the next page.
- **A chapter starts on its own title page** when the contents list gives its
  page one or two pages off: a sheet whose listed title is printed under its
  own heading, a section's cover page ("Higher Order Thinking Skills"), and a
  block whose name heads every page no longer starts again inside itself.
- **Names:** words run together in bookmarks are spaced ("Learn By Doing:
  Graphing Supply and Demand"), also for appendix and back sections; a name
  beginning "Chapterwise" keeps its first word; a chapter named only by its
  number ("Chapter 4") takes the title its first page prints in big type.
- **Checked against 349 books before and after:** four of these rules were
  narrowed where they had lost a real start: chapters whose names only end
  alike, a sub-heading part-way down a page, an "Answer" heading over a
  question naming the chapter, and a big heading naming its own section.
- Checks: full (tools.checks)

## [2.11.0] - 2026-12-18

Chapters found on more kinds of book (from a check of the books in the class
folders).

- **Unit pages the contents list cannot place.** A book joined from pieces
  whose page numbers start again ("Page 3 of 9"), or whose list numbers its
  units without the word "Unit", now starts each unit on the page that prints
  its own numbered heading. Page ranges written "Pg. 73 to 88" are read, and a
  unit heading only a little bigger than the text counts when it names the
  unit (but not when the same line heads several pages, or names a test or
  worksheet). Roman unit numbers (UNIT IV) are kept.
- **A chapter that opens part-way down a page**, under the answers of the
  chapter before ("CHAPTER 5" halfway down), is found and named from its own
  heading. Only the next chapter number counts, and not once the numbers
  start again, so an answers section that lists "Chapter 1, 2, 3" again is not
  split into chapters. Not yet on picture-only scans.
- **Numbered topics are not chapters.** A bookmark list that names every topic
  ("1.2.3 Similarity") under its chapter gives one file per chapter. Each
  topic belongs to the nearest chapter of that number before it, so a book in
  two Parts that both number from 1 keeps both Parts' chapters.
- **Chapters named from file names.** A bookmark that is a file's name ("Final
  004", "3.pdf", "Probability pdf") gives way to the name printed on the page
  or in the contents; a real name keeps its own number ("Revision Test 1").
- **A rescanned page is searchable** like the rest of the book when
  "Searchable text" is on.
- **Bookmarks that go deeper than the chapters.** Where every chapter's
  bookmark has its own topics under it ("1.1 Graphs", "Chapter Summary",
  "Review Exercises", "Practice Problems"), the chapters are the files and the
  topics stay inside them; one maths book had become 240 files. Such books
  were sometimes thought to have a bookmark on every page and their bookmarks
  were not used at all; now they are. An index or answers section listed
  letter by letter stays one section, and an "Untitled" bookmark is passed
  over. Chapters set at two levels of the outline (chapter 1 at the top, the
  rest under "Section 1"), a chapter put inside the one before by mistake,
  "C-1" / "Ch-1" chapters over a bookmark per slide, and a "1-2 Cumulative
  Test" shared by the chapters are all read right. A Unit or Part over its
  chapters is unchanged, and so is a book of sample papers or an outline of
  file names that lead to no page.
- **Front matter.** Short bookmarked pieces before the first chapter
  ("Statement", "Other Books By", "IFC-1") are front matter, not chapter files,
  and a back cover or advert on the last two pages ("Page 1", "... back") is no
  longer a file of its own. A first chapter whose opening page sits among the
  contents pages (the scan put two contents pages after it) is no longer taken
  into the front matter.
- Checks: full (tools.checks)

## [2.10.0] - 2026-12-17

Easier to use, with more you can fix by hand. Nothing was taken away.

- **Pages in the wrong order can be put right.** When the checks see two pages
  the wrong way round, "Questions" shows both side by side with a "Put in right
  order" button. Nothing moves unless you press it. Any page can also be moved
  one place earlier or later from All pages (right-click, or Alt+Left and
  Alt+Right). Only the exported files change; your book is not touched, the
  move is one Ctrl+Z step, and it is remembered when you open the same book
  again.
- **Move a run of pages** that belongs somewhere else (the "belongs between
  pages X and Y" warning), with the same tool.
- **A page scanned twice** can be left out with one button on its warning.
- **Replace or add a rescanned page.** Pick a PDF or a picture and it goes into
  the exported files in place of the bad page, or beside it. Your book is not
  changed.
- **Straighten by hand** a page that is tilted too much for the automatic fix.
- **One place to check:** Questions, Auto fixes and Bad pages are now three tabs
  of one "Check" screen, so the left panel is shorter (7 places down to 5).
- **One message bar** instead of up to five stacked ones.
- **A tidier ribbon:** buttons that repeated one right beside them are gone
  (every action still has at least two ways to reach it), and the Review screen
  keeps its rare buttons in one "More" menu.
- **Keys follow the left panel:** Ctrl+1 to Ctrl+7 go to the places in the order
  they are listed. The size limit sits next to compression.
- **Plainer words:** "Needs you" is now "Questions", "Fixed for you" is "Auto
  fixes", "Rescan list" is "Bad pages".
- **Chapter starts and part headings** are found better in books whose hidden
  text is badly read: page numbers printed stuck to the running header are now
  read, and headings set in small capitals are read again from the page picture
  when their hidden text is garbled. A back section's own "Part A / Part B"
  headings become its parts.
- **A chapter start is "sure" only when the book agrees.** When the book's own
  page numbers or the chapter's title page point to another page, the start is
  marked "?" and says why, instead of being taken as sure.
- **Fixed:** a PDF whose bookmarks pointed backwards could give chapters that
  overlapped (one stray bookmark no longer throws away the good ones after it).
  A page range printed after a chapter's name is no longer part of its name;
  names like "Depreciation as per A.S. 6" keep their ending.
- **Moving a page across a part line** works with parts as files: each part
  starts where its own first page lands, and the bookmarks follow.
- **Missing pages:** each run of missing printed pages has its own place to
  insert the rescan. When the place is not sure, Split+ asks you to choose it
  in All pages.
- **Undo learned** takes off only the fixes it put back; page moves you made
  since stay. Rescan files are no longer kept open while Split+ runs, so you
  can replace or delete them, and a changed file is read again.
- Checks: full (tools.checks)

## [2.9.2] - 2026-12-16

- **A chapter that starts part way down a page** is found again when you turn
  that page, so the two files are cut in the right place.
- **Chapter table:** "Use these pages" no longer replaces the chapter names on
  screen (including ones you typed) with the contents page's own wording.
- The record of your corrections now says which page turns were yours.
- Checks: full (tools.checks)

## [2.9.1] - 2026-12-16

Fixes from a full check of 2.9 (32 items).

- **Replace is safe and tidy.** It no longer deletes the part files of an
  earlier export when you export chapters only; it takes away the old files of
  a renamed, joined or split chapter (only files Split+ wrote and you have not
  changed) and lists them before you answer; it never writes over another
  book's files that share the name; and it stops before writing anything when
  one of the files is open in another program.
- **Undo keeps everything.** Ctrl+Z no longer loses the parts found while you
  were editing; "Undo learned" and Fixed for you's Undo are Ctrl+Z steps.
- **Chapter table:** renaming a chapter with no number no longer shows an
  error; Appendix, Project Work and Answers keep their own rows; an empty first
  row must be filled in or removed.
- **Parts are found again at once** after you move a start, not after the page
  checks.
- Clearer words and boxes on several screens; the smallest window shows every
  button.
- Also: a second join of the same files, a damaged settings file, By chapter's
  growing "(2)" files, an update download kept when Split+ is busy, and a
  chapter's missing first page now on the Rescan list.
- Checks: full (tools.checks)

## [2.9.0] - 2026-12-12

- **Better chapters in a book Split+ has not seen.** The whole contents list
  is now fitted to the book at once, so running headers are no longer taken
  for chapters. A contents page whose hidden text is incomplete is read from
  its picture.
- **Chapter table** (Ctrl+T): type the page each chapter starts on. An amber
  bar says when the chapters do not add up.
- **One Review screen** goes through every chapter: number, name, parts and
  the start page, with the page before shown beside it. Cancel puts the whole
  book back as it was.
- **Two export buttons:** "Export chapters" and "Export chapters + parts".
- Fewer false "chapters do not add up" warnings.
- Checks: full (tools.checks)

## [2.8.0] - 2026-12-12

- **Three steps above the chapter list:** Check, Make, Export.
- **One Output tab** for how files are saved; rarely used settings are
  under More.
- **Questions are picture cards** answered Yes or No, with one answer for a
  whole group.
- **Better chapter starts** in books scanned sideways, and from the page
  numbers printed in the book.
- **Fewer false parts** inside chapters.
- **"Fixed for you" says what was checked.**
- Fixed: the window could lock up if books arrived while its first pictures
  were loading.
- Checks: full (prodcheck prodcheck_20261212_131548.json, one book rerun alone
  prodcheck_20261212_151632.json)

## [2.7.1] - 2026-12-11

- **Part lines follow a turned page.** When a page is turned (by you, by
  Undo, or by the page checks), the guessed part lines on it are measured
  again on the page as it will be saved, so a part file no longer starts at
  a line found on the sideways page.
- Checks: quick (screens only; chapter finding and export unchanged since 2.7.0)

## [2.7.0] - 2026-12-11

- **A chapter keeps its own opener.** In books where a "Unit 2" line and a
  big chapter number sit above the chapter title, they now go into that
  chapter's file, not the end of the chapter before.
- **Join only is a tool of its own.** Choose the joined file's name and
  folder; it never overwrites a file. Right-click a file to move it up or
  down or take it out.
- **Join sets in a folder** (Home tab): finds every set of parts in a folder
  by their names and joins each into one PDF, one after another; a set that
  is already joined comes unticked. "Leave out a page scanned twice" is on.
- Plainer words when joining ("files", not "parts of one book").
- Checks: full (prodcheck prodcheck_20261211_152757.json)

## [2.6.0] - 2026-12-10

- **Welcome card** on a first install: what Split+ does in three steps and
  its own words in plain English (Help > Welcome guide opens it again).
  Hover over Needs you, Fixed for you, Rescan list, a "check" mark or
  Re-analyse for what it means.
- **Help > Report a problem** copies what went wrong (your home folder is
  hidden) and opens the problem page on GitHub, ready to paste.
- **The Export button counts the files really written:** front matter that is
  not written is no longer counted, and a paper with its marking scheme in
  one file counts once.
- **A page shared by two chapters** (cut half-way down) is marked on both rows.
- **A damaged PDF** that Split+ had to repair to read now says so.
- **Updates come only from Split+'s own releases page.** The "Update
  source..." button is gone.
- **Re-analyse asks first** when the book has changes not exported yet.
- **Split into parts on a chapter file** lists the parts Split+ found far down
  the file (with their page), so they are seen.
- Plainer words on the Output tab ("Class folders", "Book - Ch-06 - Title").
- Checks: quick (screens only; chapter finding and export unchanged since 2.5.0)

## [2.5.0] - 2026-12-10

- **Nothing is lost by accident.** Removing a book whose changes are not
  exported asks first. Replace lists the files it will overwrite before it
  does anything.
- **Split into parts** has Cancel (puts back every line and turn, and Ctrl+Z
  brings them back again), "Done, keep changes", right-click on a page or a
  line, page turns (Ctrl+R / Ctrl+Shift+R / Ctrl+U) and buttons for Keep,
  Remove, Keep all, Remove all and No parts.
- **Review** has Undo, Previous and Next buttons.
- **Join parts** can be stopped; nothing is saved and the parts are not touched.
- **Needs you:** a page that may be sideways can be turned by hand, with an
  Undo button beside it. The plan has an Undo button too.
- **All pages:** Leave out / Keep act on all the picked pages, as one Ctrl+Z step.
- **Right-click** on History, By chapter and Rescan rows.
- **Fixed:** Ctrl+Z after "Leave page out" or "Keep page" undid the change
  before it instead.

## [2.4.0] - 2026-12-10

- **Turning pages now shows.** Every page picture shows the page as it will be
  saved, turns included. Before, a turn seemed to do nothing, so it was easy to
  press it again (turns add up) or to turn a page the app had already turned.
- **All pages** (left panel, Ctrl+7): every page of the book small, with marks
  for pages that look sideways or upside down and for pages already turned.
  Pick one or many (click, Shift, Ctrl, Ctrl+A, "Pick marked") and turn them
  together with the buttons, Ctrl+R / Ctrl+Shift+R / Ctrl+U or the right-click
  menu. Each turn is one Ctrl+Z step.
- **Right-click menus** on a chapter row, a page picture, a Needs-you row and a
  part line, each acting on what was clicked. The Menu key or Shift+F10 opens
  the menu of what is picked.
- **Split a chapter into parts yourself** (chapter menu "Split into parts…",
  Chapters > Parts, Ctrl+P): click on a page to draw a line, drag it, name it
  from your list (1-9) or type a name. A line always lands in a white gap
  between lines of print, never through text or a picture, also on pages that
  are straightened when they are cleaned. Part files go in a folder beside the
  chapter file.
- **Split a chapter file later** (Home > Chapter file, Ctrl+Shift+P, or History
  "…" > "Split a chapter file of it…"): open a chapter PDF made earlier and
  draw its part lines; the parts go in a new folder and the chapter file is
  never changed.
- **Your part lines and turns are remembered.** Open the same book again and
  they come back as you left them (shown in the learned bar; "Undo learned"
  removes them).
- **Smaller files.** New choice "Quality and size": Compression off / Smaller
  (identical) / Much smaller (looks identical). The new default is Lossless +
  Smaller (identical): every page is checked to look exactly the same. A book
  whose pages share one list of pictures went from 869 MB of chapter files to
  131 MB. "Much smaller" re-saves pictures and keeps any page where a mark as
  small as a decimal point would fade. If you used "High Crisp", 2.4 moves you
  to Lossless once.
- The Output tab fits the window again: file choices moved to a new **Files**
  tab (key tip F).
- Fixed: the first start after an update could close at once (it said
  "Updated to …" never).
- Also: turning a page re-checks its part lines; an export refuses a part line
  that would cut through print; unsaved changes are asked about when you close
  or update; "Add folder" shows earlier split outputs unticked; "Replace" removes
  only old part files it made itself and that are unchanged.

## [2.3.0] - 2026-12-08

- **Cleaner chapter names.** Where the contents page is badly scanned, the
  name now comes from the chapter's own first page, so names like
  "Special Purpos~ Books I-Cash Bciok" or "0 Accounting Equation" come out
  right. Words run together ("RecordingofTransactions") are split, and a
  number in front of a name ("Chapter-3:", "1.") goes into the chapter number.
- **No false chapter inside a chapter.** A heading on a page that the book
  itself numbers as part of a chapter (page 20.4 of chapter 20) is no longer
  made a new chapter.
- **Far fewer questions.** Guessed parts (MCQs, exercises) are asked about
  only when you save parts as files of their own; bad-scan notes are on the
  Rescan list only. On a 780-page book, Needs you went from 78 to 3.
- **Easier correcting.** In the chapter panel you can type the name (or
  press F2), the chapter number, and the first and last page; "1 page
  earlier / later" and "Join with the one before" are next to them. Every
  change says what it did, and Ctrl+Z (Chapters > Undo) takes it back.
- The Needs you bar now has a button for possible chapters to decide.
- Fixed: for a few seconds after each notice, keyboard shortcuts did nothing.

## [2.2.1] - 2026-12-08

- **Split+ is free software.** It is released under the GNU Affero General
  Public License 3.0 (it uses PyMuPDF, which is under the same licence). The
  source code of each version is public at
  https://github.com/acgupta-gh/split-plus-source. Split+ comes with NO
  WARRANTY.
- **Licences included.** The installer shows the licence, and the program
  folder now holds `LICENSE.txt` and `THIRD-PARTY-LICENCES.txt`, the licences
  of everything Split+ includes (Python, PyMuPDF and MuPDF, Qt for Python,
  OpenCV, NumPy, PyWinRT). Help > About says so and links to the source.
- The installer no longer carries two packages Split+ never used.
- Also includes everything in 2.2.0 (join parts, new logo, start-up, History),
  which was not published as a download.

## [2.2.0] - 2026-12-07

- **Join parts into one book** (Home > Join parts, Ctrl+Shift+J). For a book
  scanned in several files: pick the parts, check their order (move up or
  down, or take one out), and Split+ joins them into one book. Then it finds
  the chapters across the whole book: a chapter that ran from Part 1 into
  Part 2 comes out whole, and the contents page in Part 1 now covers the
  chapters in Part 2. The files are named without "_P1" and saved beside the
  parts. Your part files are never changed.
- **Join check.** A page scanned twice where two parts meet is shown, with a
  tick box to leave it out. Pages missing at a join appear in the rescan list
  like any missing page. The rescan list also says which part file to rescan
  ("Part 2, page 14"), on screen and in the saved list.
- **Suggested, never automatic.** Files named ..._P1, ..._P2 (or "Part 1",
  "Vol 1") in one folder, or two books in one folder whose printed page
  numbers carry on, show a bar: "look like parts of one book. Join them?"
  Files ending in a bare _1, _2 are never taken for parts (those are usually
  different books or editions). "Not parts" hides the suggestion.
- **Join only (save one PDF)** joins the parts and saves the one PDF beside
  them without splitting. **Save joined book** (Home > Joined) does the same
  for a joined book in the list. A file that is already there is kept; the
  new one gets " (2)".
- **New logo, now in the taskbar.** An open book in two halves with a gold
  cut line and a gold +. The taskbar, the window, the shortcuts and the
  installer all show it (the taskbar showed a blank icon before). The window
  title reads "Split+ by AC GUPTA".
- **Light / dark switch at the top right** (Ctrl+Shift+L), as in Tax+.
- **Narrower left panel** that folds to icons (button at its foot, Ctrl+B).
- **Page panel hides fully.** The first-and-last-page panel beside the
  chapter list hides with its arrow or F6; the list then takes the whole
  width. A slim "Pages" strip brings it back. Split+ remembers your choice.
- **Opens as you left it:** same window size and place (if that screen is
  still there, and never larger than the screen), and the same place
  (Chapters, History...) in front.
- **History:** a search box, sort by newest or by name, and per book "Open
  the book again" and "Remove from history" (the files on disk are never
  deleted).
- **Recent splits on the start screen:** the last 5, one click to their
  folder or to open the book again.
- **Right-click a book** in the left list: Show in folder, Re-analyse,
  Remove from the list.
- **Faster start:** the window appears about 0.6 s sooner (places and
  dialogs you have not opened yet are built just after it shows).
- **Uninstall keeps your work:** History, chapter matches, learned layouts,
  corrections and settings stay; only caches and downloads are removed.
- **Join parts fixes:** a part moved or renamed after the check is reported
  (the Join button no longer seems to do nothing); a join check that could
  not run no longer reads as "no page is repeated"; parts suggested from
  their printed page numbers keep that order; removing a joined book can no
  longer delete the working copy of a book joined just after it.

## [2.1.0] - 2026-12-07

- **By chapter, across books** (new place in the left panel, Ctrl+6). Tick
  books you have already split. Split+ matches their chapters by title. You
  confirm each match once per subject, and Split+ remembers it. Then it either
  copies every book's version of a chapter into one chapter folder
  (`<Subject>\<NN Chapter>\<Book> - Ch NN - Title.pdf`), or joins them into one
  PDF per chapter with a bookmark for each book. Nothing is overwritten. A file
  that already exists is kept, and the new one gets " (2)".
- **Learns from your fixes.** Open a book you have exported before and your own
  chapter starts come back. If you made the same fix again and again for one
  publisher (for example, every chapter one page later), Split+ applies it to
  that publisher's next book. Each learned change is labelled "learned", and a
  blue bar under the plan offers "Undo learned". "Export all ready" waits until
  you have opened a book once if its fixes were learned from other books.
- **No silent miss.** A page that looks like a chapter or paper opener but was
  not taken now shows up as a one-click suggestion.
- **Fast review** (Home > Check > Review, or F9). It shows one doubt at a time
  with the page large. Enter accepts, Delete rejects, Left and Right move the
  start one page, Up and Down go to the next doubt, Esc closes.
- **Output beside the book** by default (a folder named after the book). The
  Output tab's "Folder…" picks one folder for everything.
- **Export all ready (N)** on Home splits every book that has nothing in doubt,
  one after another, and shows one summary at the end.
- **Already split?** The Output tab now has a choice: Ask me (default), Keep
  both (a new "<book> (2)" folder), or Replace.
- **Open the folder** after an export (on by default).
- Add books and Add folder open where you last were.
- Split+ keeps a small record of your fixes on this PC (page numbers and
  titles only) so later engine fixes can aim at real mistakes.
- Fixed: a rare test-time warning when switching books quickly.

## [2.0.0] - 2026-12-07

Split+ 2.0 is a new app, rebuilt from the ground up. Give it a textbook,
question bank or sample-paper book (scanned or digital) and it gives back one
clean PDF per chapter, paper or marking scheme.

What is new since 1.5.3:

- **Faster** than 1.5.3 at reading and planning a book.
- **One simple window.** Your books on the left (a panel like Tax+'s), the
  chapter plan in the middle, and a ribbon across the top (like PDFrig's) with
  keyboard shortcuts. Settings live in a drawer, out of the way.
- **Finds the chapters itself.** Each chapter shows its first page, title and
  page range, marked "sure" or "check". Click one to see its first and last page
  side by side; drag an edge to move it.
- **"Needs you"** lists only the real doubts. **"Fixed for you"** lists what it
  repaired by itself (turned pages, blank pages), and each fix can be undone.
- **Missing, repeated or out-of-order pages** are found from the printed page
  numbers, and each book gets a rescan list.
- **Bad scans are flagged:** cut off at an edge, blurry, too faint, half-scanned
  or shadowed. Only clear cases reach you.
- **Chapter sections** (theory, revision, MCQs, exercises, case studies,
  answers) become bookmarks inside each chapter, or separate files if you wish.
- **Mid-page split:** where a part ends half-way down a page, the page is cut at
  that line so each file holds only its own part.
- **Bookmarks** in every output file, plus an index file for each book.
- **Duplicate-book warning:** it tells you when a book is already in the list or
  was already split, and where to.
- **A whole folder at once,** with files named in your COC style.
- **Searchable text** in scanned outputs (optional).
- **Safe export:** your original book files are never changed.
- **Updates itself.** When a new version is out, Split+ offers it, checks the
  download is genuine, installs it and reopens. It waits while a job is running.
- **Tidy after a crash.** If Split+ is closed from Task Manager or crashes,
  its background helpers now close by themselves instead of staying in memory.

Known limits (please check the plan before exporting):

- **Most chapter starts are marked "check", not "sure".** Split+ asks rather
  than guesses, so on some books the "Needs you" list is long. A start marked
  "sure" has been right on every test book.
- **A chapter can occasionally be missed** on books from publishers Split+ has
  not seen before (about 9 in 100 starts on new test books). Glance through the
  plan and add a start where two chapters run together.
- **A section can start one page off** where its first page is printed
  sideways or is a short intro page (for example a Mind Maps or Concept Maps
  section).
- **End-of-unit question sections** (such as "Value Based and HOTS Questions")
  may come out as their own file instead of staying with the last chapter.
