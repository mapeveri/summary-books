# Use cases

The reader studies technical books and wants to understand practical ideas, revisit the source, and explore questions that come up while reading.

## Implemented in the first version

| ID | Reader goal | Acceptance criteria |
| --- | --- | --- |
| UC-01 | Add a technical book to my library | Upload a PDF with selectable text. The book appears in the library and opens on a page that shows its processing state. An invalid file produces a clear error. |
| UC-02 | Learn what matters in the book | Open a study guide with notes that explain technical decisions, mechanisms, exceptions, and examples where the source supports them. Each note links to its evidence. The book page identifies pages where text extraction found nothing. |
| UC-03 | Read the original explanation | Select a citation and open the relevant physical PDF page in the reader. When the PDF provides a different page label, show both numbers. Use the physical page number when the label is missing. |
| UC-04 | Find a technical term or passage | Search within the selected book. Results include original text and a link to the relevant PDF page. An empty result explains that no passages were found. |
| UC-05 | Ask the book a question | Submit a question and get an answer based on retrieved passages. The answer links to the evidence. Show a message when the retrieved passages provide insufficient evidence. |
| UC-06 | Recover an interrupted analysis | See that analysis stopped and retry from the book page. Completed batches remain available and are reused on retry. |

## Proposed next use cases

| ID | Reader goal | Acceptance criteria |
| --- | --- | --- |
| UC-07 | Get a quick overview before reading individual notes | See a short synthesis of the book's most consequential ideas. Where the synthesis connects multiple sections, it links to supporting pages for each part of the connection. |
| UC-08 | Find an idea when I do not know the author's terminology | Retrieve relevant passages for paraphrased questions or questions in a different language from the book. Check that known relevant pages appear among the top results for a small set of real queries. |
| UC-09 | Check that a citation supports the explanation | Compare the note or answer against its cited passages. Flag claims that the cited text does not support, including claims that omit an important condition. |

Build UC-07 on the cited study notes. Use real queries from UC-04 and UC-05 to evaluate UC-08. UC-09 applies to both generated notes and answers.
