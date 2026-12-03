/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdint.h>
#include <stdio.h>

#define SECPOL_POLICY_ID_NO_POLICY 0u

struct _msg_info { unsigned type; };
typedef struct { unsigned owner; } secpol_permission_t;

enum { DRIVER = 1, OWNER = 2, DEFAULT = 0 };
static uint32_t live_policy;
static int query_error, check_error, checks;

static int secpol_get_policy_id(uint32_t *id)
{
    *id = live_policy;
    return query_error;
}

static int secpol_check_permission(const struct _msg_info *info, uint32_t type,
                                   const secpol_permission_t *permission)
{
    ++checks;
    if (check_error || type != DRIVER || info->type != permission->owner)
        return -1;
    return 0;
}

#define BRL_POLICY_HOST_TEST
#include "../../src/qnx/brl_resmgr.c"

static int expect(const char *label, const struct _msg_info *info, int wanted,
                  int wanted_checks)
{
    checks = 0;
    int got = display_access(info);
    if (got == wanted && checks == wanted_checks) {
        printf("PASS %s\n", label);
        return 0;
    }
    printf("FAIL %s: status %d expected %d, checks %d expected %d\n",
           label, got, wanted, checks, wanted_checks);
    return 1;
}

int main(void)
{
    const struct _msg_info owner = {.type = OWNER};
    const struct _msg_info other = {.type = DEFAULT};
    const secpol_permission_t permission = {.owner = OWNER};
    int failed = expect("policy ID zero keeps existing access", &other, 0, 0);

    live_policy = 1806;
    failed |= expect("policy loaded after startup denies access", &other, EPERM, 0);

    display_policy_id = live_policy;
    display_type = DRIVER;
    failed |= expect("active policy without permission denies access", &owner, EPERM, 0);

    display_permission = &permission;
    failed |= expect("owner type allowed", &owner, 0, 1);
    failed |= expect("default type denied", &other, EPERM, 1);

    check_error = -1;
    failed |= expect("permission errors deny access", &owner, EPERM, 1);
    check_error = 0;
    query_error = -1;
    failed |= expect("policy query errors deny access", &owner, EPERM, 0);
    query_error = 0;

    ++live_policy;
    failed |= expect("replacement policy denies access until restart", &owner, EPERM, 0);
    return failed;
}
