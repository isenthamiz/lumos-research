# Sample Service Operations Guide

Applies to: sample-service 2.x
Last updated: 2025-03-02

## Request handling

Incoming requests are processed by the dispatcher and forwarded to the backend pool.

## Retries

When a backend call fails with a retryable error, the service retries the request.
The service makes up to five attempts in total before returning an error to the caller.
Retries use exponential backoff starting at 200 ms.

## Timeouts

Each attempt times out after 2 seconds.
