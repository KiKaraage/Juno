- avoid em dash in both responses & code
- prefer Standard Technical English, imperative mood

## commits
- prefer atomic commits instead of fewer commit with big changes
  - format: `scope: objectives within standard commit length`

## code
- if a function/utility can be used in multiple occasions, extract it
- avoid code comments
  - when finding potential repeatable symptoms, write a skill for it instead
  - in this dir, /.agents/skills/<action-name>/SKILL.md
  - prefer action or file scope as skill name rather than literal learnings so they can be triggered properly when we get into the subject of the problem
- run the lint and checks needed for the change before committing
  - `python3 -m unittest discover -s tests`
  - `flatpak run --command=luma --filesystem=home org.projectluma.Sdk//44 lint`, `inspect` and `test`
