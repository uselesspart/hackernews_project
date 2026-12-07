# Hacker News Tech Analytics

## Platform

Web application, Russian interface. React/TypeScript frontend and a Python/FastAPI server with SQLite.

## Product Purpose

Explore how technologies are discussed on Hacker News: mentions in story titles, discussion context,
whole-comment and aspect sentiment, engagement, and experimental weekly mention-share forecasts.

## Confirmed Constraints

The owner will demonstrate the application locally and stream it at the project defense; public hosting is unnecessary.
The demo must run without external font or asset requests. Historical records cover April–August 2024.
Partial human annotation has been evaluated: 145 comments, 400 holdout titles and 100 neighbor pairs.
One reviewer; limited sample. Historical AI-label experiments remain separate. Aspect sentiment is experimental.
Dataset and annotation files live under ignored artifacts directories and must not enter frontend bundles.

## Existing Workflows

Search a technology, inspect its profile, compare two or three technologies, explore the semantic map,
filter categories, and run server-side Word2Vec neighbor inference from the methodology page.
The source of displayed counts, projections and neighbors is the existing API; do not invent values for visual effect.

## Current Request

The owner requested using Taste Skill and Impeccable to make the existing project's design more distinctive.
This changes visual presentation and navigation while retaining the application's established analysis workflows.
