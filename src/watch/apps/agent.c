/* SPDX-License-Identifier: Apache-2.0 */
/* apps/agent.c: the Agent app: the Chat app's screens (apps/chat.c) on files of their own, for the sessions of an agent console. One room per Claude Code session: the end of each answer
 * as a bubble, and what is typed here goes to the session; y / n answers an open permission ask (the phone side: the Android app's Soda.kt). The keyboard: "kbcore.h", through chat.c. */
#define CHAT_IN "/user/agentin.bin"
#define CHAT_OUT "/user/agentout.bin"
#define CHAT_KB "/user/agent.kb"
#define CHAT_TITLE "Agents"
#define CHAT_HINT "Set up the agent console in the phone app"
#define CHAT_NO_EXPORT
#include "chat.c"

APP_EXPORT(agent, "Agent", 0, chat_create, chat_back, chat_destroy)
