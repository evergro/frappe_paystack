# Evergro modifications and additions

Copyright (c) 2026 Evergro Landscapers, all rights reserved. Not licensed for use or redistribution except by Evergro.

This repository is a fork of [mymi14s/frappe_paystack](https://github.com/mymi14s/frappe_paystack), which is MIT licensed. The upstream code stays under the MIT licence in [`license.txt`](license.txt), and that notice is kept as the MIT licence requires. Anyone may use the upstream code under those terms.

Everything Evergro changed or added after the fork is proprietary. That means every change in a commit after the fork commit `546aa26` (upstream merge of pull request 12, 2026-08-12), including new files, specs, tests, pages, doctypes and docs. Where Evergro changed an upstream file, the Evergro changes are proprietary and the unchanged upstream lines remain MIT.

The two parts are distributed together in this repository. The MIT licence permits that, so the combined app is treated as proprietary overall (SPDX `MIT AND LicenseRef-Evergro-Proprietary`), with the upstream MIT notice kept.

To tell which is which, use git history. Run `git log 546aa26..HEAD` for Evergro commits, and `git blame` or `git diff 546aa26 -- <file>` to see which lines of a file Evergro changed. The Evergro commits are by Ntando Mazibuko. The upstream commits are by Emmanuel Anthony.

This file is a plain statement of intent, not legal advice.
