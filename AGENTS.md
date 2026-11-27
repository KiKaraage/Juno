- avoid em dash in both responses & code
- prefer Standard Technical English, imperative mood

## shared language
- use the terms in docs/glossary.md for places, sections, parts, fields and modes
- when a human uses an everyday word, map it to the precise term and teach that term in the reply
- separate the observed symptom from the proposed fix; name the field or part involved
- point to the matching glossary entry when introducing a new term

## code
- if a function/utility can be used in multiple occasions, extract it
- avoid code comments
  - when finding potential repeatable symptoms, write a skill for it instead
  - in this dir, /.agents/skills/<action-name>/SKILL.md
  - prefer action or file scope as skill name rather than literal learnings so they can be triggered properly when we get into subjects of the problem

## checks & commits
- run lint and checks needed before commit
  - `python3 -m unittest discover -s tests`
  - `flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 lint`, `inspect` and `test`
- rebuild and reinstall the Flatpak after UI or packaging changes
  - `flatpak run org.flatpak.Builder --user --install --force-clean "$(mktemp -d)/juno-flatpak/build" flatpak/io.github.kikaraage.Juno.json`
- prefer atomic commits instead of fewer commit with big changes
  - format: `scope: objectives within standard commit length`
- after long big changes, put handoff prompt in final response (ready to copy to start next session)