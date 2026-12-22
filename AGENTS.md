# Git workflow for travelAgent

1. Start each new task on a new `feature/<short-description>` branch created
   from `main`. Keep follow-up edits for that task on the same feature branch.
2. Test the changes, commit them, and push the feature branch to GitHub.
3. Share a link to the branch or comparison and stop. The user reviews and
   merges the changes manually on GitHub.

Do not merge locally or on GitHub, enable auto-merge, push directly to
`main`, or pull merged changes into the local checkout unless the user
explicitly requests that specific action.
