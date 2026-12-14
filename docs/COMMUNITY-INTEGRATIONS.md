# Community integrations

Integrations built and maintained by other people, in their own repositories.
They are listed here so you can find them. They are **not** part of Claude SEO:
the maintainer has not audited their code, does not ship or update them, and
cannot support them. Read an integration's code and install script before you
run it, the same as for any third-party tool, and send questions and bug
reports to its own repository.

DataForSEO is the only paid SEO data provider that Claude SEO integrates or
lists. An integration that connects a different paid provider of search
results, keyword, backlink, traffic or AI visibility data, or a paid scraping
service, is not listed here. The Firecrawl crawling extension that ships with
Claude SEO is the one deliberate exception.

## Listed

No integrations are listed at the moment.

## Getting listed

Open an issue with a link to the repository. An integration is listed when it:

1. Lives in its own public repository with an open-source licence.
2. Says plainly who maintains it and whether the maintainer sells the service
   it connects to.
3. Says what it costs to use, including any paid API behind it.
4. Carries no tracking or affiliate links (no UTM parameters, no referral
   codes) in skill files, scripts or docs.
5. Installs only into the user's own directories, has an uninstall script, and
   does not change Claude SEO's files or dependencies.
6. Keeps credentials out of the repository and out of command output.
7. Treats fetched page content as untrusted data in its skill instructions.
8. Does not connect to a paid SEO data provider other than DataForSEO (search
   results, keywords, backlinks, traffic estimates or AI visibility) or to a
   paid scraping service, whether the maintainer sells it or not.

A listing is removed if the repository is archived, stops meeting these
points, or is reported for behaviour its README does not disclose.

"Official SEO MCP Servers" in `docs/MCP-INTEGRATION.md` is a different list:
it covers MCP servers for Google data sources and the DataForSEO extension
that ships with Claude SEO.
